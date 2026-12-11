#!/usr/bin/env python3
"""Check timing and sensor response for the preregistered first HY-SRF05 CSV."""

import argparse
import csv
import math
from pathlib import Path
from statistics import median
import subprocess
import sys


REQUIRED_COLUMNS = {"t", "tick", "distance_mm", "sensor_valid"}
SAMPLE_RATE_HZ = 10
SAMPLE_COUNT = 100
MIN_VALID = 95
MIN_MEDIAN_MM = 270
MAX_MEDIAN_MM = 330


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        columns = reader.fieldnames or []
        if not REQUIRED_COLUMNS.issubset(columns):
            missing = ", ".join(sorted(REQUIRED_COLUMNS.difference(columns)))
            raise ValueError(f"missing column(s): {missing}")
        if len(set(columns)) != len(columns):
            raise ValueError("duplicate column names")
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"line {reader.line_num}: field count does not match header")
            rows.append((reader.line_num, row))
        return rows


def valid_distances(rows):
    distances = []
    for line, row in rows:
        value = row["distance_mm"]
        flag = row["sensor_valid"]
        if flag == "0":
            if value:
                raise ValueError(f"line {line}: invalid sample must have an empty distance_mm")
            continue
        if flag != "1":
            raise ValueError(f"line {line}: sensor_valid must be 0 or 1")
        try:
            distance = float(value)
        except ValueError:
            raise ValueError(f"line {line}: valid sample must have a numeric distance_mm") from None
        if not math.isfinite(distance) or distance <= 0:
            raise ValueError(f"line {line}: valid sample must have a finite positive distance_mm")
        distances.append(distance)
    return distances


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="first sensor CSV captured at 10 Hz")
    args = parser.parse_args()

    try:
        rows = read_rows(args.csv)
        timing = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("check_log.py")),
             str(args.csv), "--rate", str(SAMPLE_RATE_HZ)],
            check=False,
        )
        if timing.returncode:
            return 1
        if len(rows) != SAMPLE_COUNT:
            raise ValueError(f"{len(rows)} rows, expected {SAMPLE_COUNT} measurement attempts")
        distances = valid_distances(rows)
    except (OSError, ValueError, csv.Error) as error:
        print(f"VOID  {args.csv}: {error}")
        return 1

    midpoint = median(distances) if distances else None
    midpoint_text = f"{midpoint:.1f} mm" if midpoint is not None else "unavailable"
    sensor_pass = (
        len(distances) >= MIN_VALID
        and midpoint is not None
        and MIN_MEDIAN_MM <= midpoint <= MAX_MEDIAN_MM
    )
    verdict = "PASS" if sensor_pass else "FAIL"
    print(
        f"SENSOR {verdict}: valid={len(distances)}/{len(rows)} (minimum {MIN_VALID}), "
        f"median={midpoint_text} (expected {MIN_MEDIAN_MM}-{MAX_MEDIAN_MM} mm)"
    )
    return 0 if sensor_pass else 2


if __name__ == "__main__":
    sys.exit(main())
