"""Audit session-six CSV timing, then summarize contiguous target segments."""
import argparse
import csv
import itertools
import math
from pathlib import Path
import statistics as st
import subprocess
import sys


def audit(path):
    check = Path(__file__).with_name("check_log.py")
    proc = subprocess.run([sys.executable, "-B", str(check), str(path), "--rate", "10"],
                          capture_output=True, text=True)
    if proc.returncode not in (0, 1) or not proc.stdout.startswith(("PASS", "VOID")):
        raise RuntimeError(proc.stderr or proc.stdout)
    return "VOID" if proc.returncode else "PASS"


def segments(rows):
    center = "requested_center_mm" in rows[0]
    target, height = ("requested_center_mm", "center_mm") if center else ("requested_mm", "z_mm")
    for key, block in itertools.groupby(rows, lambda row: row[target]):
        group = [x for x in block if x["state"] != "before"]
        if not key or not group or float(key) <= 0:
            continue
        ref = float(key)
        def valid(x):
            return (x["sensor_valid"] == "1" and x[height] and math.isfinite(float(x[height]))
                    and x["state"] == "hold")
        arrival = next((i for i, x in enumerate(group)
                        if valid(x) and abs(float(x[height]) - ref) <= 10), None)
        if center:
            window = group[-50:]
        else:
            window = [] if arrival is None else group[arrival:arrival + 100]
        n = 50 if center else 100
        label = "center-last5" if center else "bottom-first10"
        base = [label, ref, len(window)]
        if len(window) != n or not all(valid(x) for x in window):
            yield base + ["incomplete"] + [""] * 7
            continue
        z = [float(x[height]) for x in window]
        hits = [abs(v - ref) <= 10 for v in z]
        longest = max((len(list(g)) for ok, g in itertools.groupby(hits) if ok), default=0)
        metrics = [st.mean(z), st.pstdev(z), min(z), max(z),
                   math.sqrt(st.mean((v-ref)**2 for v in z)), 100*sum(hits)/n, longest/10]
        yield base + ["ok"] + [round(v, 3) for v in metrics]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    files = sorted(args.folder.glob("**/*.csv"))
    files = [f for f in files if f.name not in ("index.csv", "windows.csv")]
    if not files:
        parser.error("No input CSV")
    index, windows = [], []
    for f in files:
        name = f.relative_to(args.folder).as_posix()
        status = audit(f)
        with f.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        invalid = sum(r.get("sensor_valid") == "0" and r.get("state") != "stop" for r in rows)
        last = rows[-1] if rows else {}
        index.append([name, status, len(rows), invalid, last.get("state", ""), last.get("stop_reason", "")])
        if status == "PASS" and f.name.endswith("-demo.csv"):
            windows.extend([name] + row for row in segments(rows))
    for filename, header, data in [
        ("index.csv", "path,timing,n,invalid_except_stop,last_state,stop_reason", index),
        ("windows.csv", "path,window,target_mm,n,status,mean_mm,sd_mm,min_mm,max_mm,rms_error_mm,in_pct,longest_s", windows),
    ]:
        with (args.folder / filename).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header.split(","))
            writer.writerows(data)
    print(f"{len(index)} logs, {sum(x[1]=='VOID' for x in index)} VOID, {len(windows)} segments")


if __name__ == "__main__":
    main()
