#!/usr/bin/env python3
"""Capture 100 fresh HY-SRF05 readings at a nominal 10 Hz on a Pi 3."""

import argparse
import csv
from pathlib import Path
from queue import Empty, Queue
from statistics import median
import time


TRIG_GPIO = 17
ECHO_GPIO = 18
SAMPLE_RATE_HZ = 10
SAMPLE_COUNT = 100
MIN_TRIGGER_INTERVAL_S = 0.060
ECHO_TIMEOUT_S = 0.040
MIN_ECHO_NS = 100_000
MAX_ECHO_NS = 27_000_000
SOUND_MM_PER_NS = 0.000343


def read_distance_mm(gpio, chip, edges):
    while True:
        try:
            edges.get_nowait()
        except Empty:
            break

    if gpio.gpio_read(chip, ECHO_GPIO):
        return None

    gpio.tx_pulse(chip, TRIG_GPIO, 15, 10, pulse_cycles=1)
    deadline = time.monotonic() + ECHO_TIMEOUT_S
    rise = None
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            level, timestamp_ns = edges.get(timeout=remaining)
        except Empty:
            break
        if level == 1:
            rise = timestamp_ns
        elif level == 0 and rise is not None:
            width_ns = timestamp_ns - rise
            if MIN_ECHO_NS <= width_ns <= MAX_ECHO_NS:
                return width_ns * SOUND_MM_PER_NS / 2
            break
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new CSV path")
    args = parser.parse_args()

    import lgpio

    edges = Queue()

    def on_edge(_chip, _line, level, timestamp_ns):
        edges.put((level, timestamp_ns))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    distances = []
    with args.output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("t", "tick", "distance_mm", "sensor_valid"))
        rows = []
        chip = lgpio.gpiochip_open(0)
        callback = None
        try:
            lgpio.gpio_claim_output(chip, TRIG_GPIO, 0)
            lgpio.gpio_claim_alert(chip, ECHO_GPIO, lgpio.BOTH_EDGES)
            callback = lgpio.callback(chip, ECHO_GPIO, lgpio.BOTH_EDGES, on_edge)
            start = time.monotonic()
            next_sample = start
            for tick in range(SAMPLE_COUNT):
                time.sleep(max(0, next_sample - time.monotonic()))
                sampled_at = time.monotonic()
                distance = read_distance_mm(lgpio, chip, edges)
                if distance is not None:
                    distances.append(distance)
                rows.append((
                    f"{sampled_at - start:.6f}",
                    tick,
                    "" if distance is None else f"{distance:.1f}",
                    int(distance is not None),
                ))
                next_sample = max(
                    start + (tick + 1) / SAMPLE_RATE_HZ,
                    sampled_at + MIN_TRIGGER_INTERVAL_S,
                )
        finally:
            try:
                if callback is not None:
                    callback.cancel()
                lgpio.gpiochip_close(chip)
            finally:
                writer.writerows(rows)

    midpoint = f"{median(distances):.1f} mm" if distances else "none"
    print(f"{args.output}: samples={len(rows)}, valid={len(distances)}, median={midpoint}")


if __name__ == "__main__":
    main()
