#!/usr/bin/env python3
"""Run one supervised 30 Hz fan duty trial and check its sensor CSV."""

import argparse
from contextlib import ExitStack
import csv
from datetime import datetime, timezone
from pathlib import Path
from queue import Queue
import signal
import subprocess
import sys
import time

from hw.limits import MOTOR_MAX_DUTY
from tools.capture_hy_srf05 import (
    ECHO_GPIO,
    MIN_TRIGGER_INTERVAL_S,
    SAMPLE_COUNT,
    SAMPLE_RATE_HZ,
    TRIG_GPIO,
    read_distance_mm,
)


FAN_GPIO = 13
PWM_HZ = 30
APPROVED_DUTIES = (30, 25, 35)
BEFORE_S = 3
DRIVE_S = 2
ON_TICK = BEFORE_S * SAMPLE_RATE_HZ
OFF_TICK = (BEFORE_S + DRIVE_S) * SAMPLE_RATE_HZ


def stop_fan(gpio, chip):
    try:
        if gpio.tx_busy(chip, FAN_GPIO, gpio.TX_PWM):
            try:
                gpio.tx_pulse(chip, FAN_GPIO, 0, 0)
            except gpio.error as error:
                # A finite train can finish between the busy check and cancellation.
                if str(error) != "bad PWM micros" or gpio.tx_busy(chip, FAN_GPIO, gpio.TX_PWM):
                    raise
    finally:
        gpio.gpio_write(chip, FAN_GPIO, 0)


def phase(tick, duty):
    if tick < ON_TICK:
        return "before", "0.00"
    if tick < OFF_TICK:
        return "pwm", f"{duty / 100:.2f}"
    return "after", "0.00"


def capture_samples(gpio, chip, edges, writer, duty):
    start = next_sample = time.monotonic()
    for tick in range(SAMPLE_COUNT):
        time.sleep(max(0, next_sample - time.monotonic()))
        if tick == ON_TICK:
            if time.monotonic() >= start + OFF_TICK / SAMPLE_RATE_HZ:
                raise RuntimeError("Missed the preregistered PWM time window")
            gpio.tx_pwm(chip, FAN_GPIO, PWM_HZ, duty, 0, PWM_HZ * DRIVE_S)
        elif tick == OFF_TICK:
            stop_fan(gpio, chip)

        sampled_at = time.monotonic()
        state, command = phase(tick, duty)
        distance = read_distance_mm(gpio, chip, edges)
        writer.writerow((
            f"{sampled_at - start:.6f}", tick,
            "" if distance is None else f"{distance:.1f}", "", "",
            command, int(distance is not None), state, PWM_HZ,
        ))
        next_sample = max(start + (tick + 1) / SAMPLE_RATE_HZ,
                          sampled_at + MIN_TRIGGER_INTERVAL_S)
    time.sleep(max(0, start + SAMPLE_COUNT / SAMPLE_RATE_HZ - time.monotonic()))


def capture(gpio, output, duty):
    edges = Queue()

    def on_edge(_chip, _line, level, timestamp_ns):
        edges.put((level, timestamp_ns))

    fan_claimed = False
    callback = None

    def leave_fan_low():
        if fan_claimed:
            subprocess.run(["pinctrl", "set", str(FAN_GPIO), "op", "dl"], check=True)

    def cancel_sensor_alert():
        if callback is not None:
            callback.cancel()

    with ExitStack() as cleanup:
        chip = gpio.gpiochip_open(0)
        cleanup.callback(leave_fan_low)
        cleanup.callback(gpio.gpiochip_close, chip)
        gpio.gpio_claim_output(chip, FAN_GPIO, 0)
        fan_claimed = True
        cleanup.callback(cancel_sensor_alert)
        cleanup.callback(stop_fan, gpio, chip)
        gpio.gpio_claim_output(chip, TRIG_GPIO, 0)
        gpio.gpio_claim_alert(chip, ECHO_GPIO, gpio.BOTH_EDGES)
        callback = gpio.callback(chip, ECHO_GPIO, gpio.BOTH_EDGES, on_edge)
        if gpio.gpio_read(chip, FAN_GPIO) != 0:
            raise RuntimeError("GPIO13 LOW was not confirmed. Keep fan power off.")
        print(f"GPIO13 LOW 확인. 30 Hz / {duty}% 1회 시험.", flush=True)
        if input("팬 전원을 켠 뒤 팬이 정지해 있으면 RUN을 입력하세요: ") != "RUN":
            return False

        with output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("t", "tick", "distance_mm", "z_mm", "ref_mm", "fan_cmd",
                             "sensor_valid", "state", "pwm_hz"))
            print(f"0% 3초 → {duty}% 2초 → 0% 5초", flush=True)
            capture_samples(gpio, chip, edges, writer, duty)
        return True


def check_command(output, duty):
    with output.open(encoding="utf-8", newline="") as stream:
        observed = [(row["state"], row["fan_cmd"], row["pwm_hz"])
                    for row in csv.DictReader(stream)]
    expected = [(*phase(tick, duty), str(PWM_HZ)) for tick in range(SAMPLE_COUNT)]
    if observed != expected:
        raise ValueError("COMMAND VOID: unexpected row count or command sequence")
    print(f"COMMAND PASS: 100 rows, 30 Hz, 0% x 30 → {duty}% x 20 → 0% x 50", flush=True)


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("duty", type=int, choices=APPROVED_DUTIES, help="duty percent for one trial")
    args = parser.parse_args()
    if args.duty / 100 > MOTOR_MAX_DUTY:
        parser.error("requested duty exceeds the configured motor limit")
    if not sys.stdin.isatty():
        parser.error("an interactive terminal is required at the fan")

    import lgpio

    base = Path(__file__).resolve().parents[1]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S-%f")
    output = base / "logs" / f"{stamp}-fan-duty-{args.duty:02d}.csv"
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), interrupt)

    try:
        ran = capture(lgpio, output, args.duty)
        print("GPIO13 LOW. 팬 전원 모듈을 끄세요.", flush=True)
        if not ran:
            return 0
        print(f"CSV: {output}", flush=True)
        check_command(output, args.duty)
        return subprocess.run(
            [sys.executable, str(base / "tools/check_sensor_log.py"), str(output)], check=False,
        ).returncode
    except (KeyboardInterrupt, EOFError):
        print("시험 중단. 팬 전원 모듈을 끄세요.", file=sys.stderr)
        return 130
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, lgpio.error) as error:
        print(f"시험 오류: {error}. 팬 전원 모듈을 끄세요.", file=sys.stderr)
        return 1
    finally:
        if output.is_file():
            print(f"기록 보존: {output}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
