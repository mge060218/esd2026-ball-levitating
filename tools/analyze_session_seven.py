"""Summarize session seven CSVs in filename order. Times are in seconds."""
import csv
from itertools import groupby
from math import sqrt
from pathlib import Path
from statistics import mean, pstdev
import sys


def longest(flags):
    return max((len(list(g)) for ok, g in groupby(flags) if ok), default=0) / 10


def report(path, out):
    with path.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows[-1]["stop_reason"] == "exit" and float(rows[-1]["fan_cmd"]) == 0
    times = [float(r["t"]) for r in rows]
    assert all(int(r["tick"]) == i for i, r in enumerate(rows))
    assert all(0 < b-a < .15 for a, b in zip(times, times[1:]))
    assert all(r["sensor_valid"] == "1" for r in rows[:-1])
    prev = 0
    for key, group in groupby(rows[:-1], lambda r: r["requested_center_mm"]):
        part = list(group)
        start = int(part[0]["tick"])
        n = len(part)
        target = float(key)
        z = [float(r["center_mm"]) for r in part]
        ok = [r["state"] == "hold" and abs(h-target) <= 10 for r, h in zip(part, z)]
        settle = next((round(times[start+i]-times[start], 3)
                       for i in range(min(n, 100)-9) if all(ok[i:i+10])), "")
        fixed = [""] * 6
        if n >= 200:
            sign = 1 if target > prev else -1
            fixed = [round(times[start+i]-times[start], 3) for i in (100, 199)]
            fixed += [sum(ok[100:200]), longest(ok[100:200]),
                      round(sqrt(mean((v-target)**2 for v in z[100:200])), 2),
                      round(max(0, max(sign*(v-target) for v in z[:200])), 2)]
        prev = target
        first = ok.index(True) if any(ok) else n
        for label, end in [("after_entry", n), ("first_305", first+305)]:
            if first >= n or end > n or (label == "first_305" and target != 100):
                continue
            vals = z[first:end]
            flags = ok[first:end]
            drop = max(vals[i]-vals[j] for j in range(len(vals))
                       for i in range(max(0, j-20), j+1))
            out.writerow([path.name, start, int(target), n, label, len(vals),
                          round(mean(vals), 2), round(pstdev(vals), 2), min(vals), max(vals),
                          round(100*mean(flags), 2), longest(flags), round(drop, 1),
                          settle, *fixed])


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("file start_tick target_mm ticks window samples mean_mm sd_mm min_mm max_mm pct longest_s drop_20ticks_mm settle_s t100 t199 fixed_pct fixed_longest_s rms_mm overshoot_mm".split())
    for file in sorted(Path("logs/session-seven").glob("*-demo.csv")):
        report(file, writer)
