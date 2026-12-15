#!/usr/bin/env python3
"""Run supervised ball-height control on the existing Raspberry Pi wiring."""

import os
from types import SimpleNamespace
from collections import deque
from contextlib import ExitStack
import csv
from datetime import datetime, timezone
from itertools import count
import math
from pathlib import Path
from queue import Queue
import select
import signal
from statistics import median
import subprocess
import sys
import time

from hw.limits import (DEMO_LIFT_DUTY_PCT, DEMO_LIFT_SECONDS, DEMO_MAX_HOLD_PCT,
                       DEMO_STOP_DISTANCE_MM, STALL_TIMEOUT_S, clamp)
from tools.capture_fan_open_loop import FAN_GPIO, PWM_HZ, stop_fan
from tools.capture_hy_srf05 import (
    ECHO_GPIO, MIN_TRIGGER_INTERVAL_S, SAMPLE_RATE_HZ, TRIG_GPIO, read_distance_mm,
)


PERIOD_S = 1 / SAMPLE_RATE_HZ
PWM_CYCLES = PWM_HZ // SAMPLE_RATE_HZ
BEFORE_TICKS = 3 * SAMPLE_RATE_HZ
MAX_SAMPLE_GAP_S = 1.5 * PERIOD_S  # Same timing criterion as tools/check_log.py.
RATE_WINDOW_SAMPLES = 3
RETURN_BAND_MM = 20.0
MIN_START_SAMPLES = math.ceil(0.9 * BEFORE_TICKS)
LOOKAHEAD_S = 1.0
MIN_EARLY_HANDOFF_S = 1.2
EARLY_HANDOFF_DISTANCE_MM = 35.0
BRAKE_ENTRY_RATE_MM_S = 30.0
LIVE_CALIBRATION = ((0.0, 499.2), (40.0, 450.9), (300.0, 208.4))
LIVE_REFERENCE_RATE_MM_S = 32.0
LIVE_LAUNCH_HANDOFF_MM = 8.0
SUPPLY_LABELS = {"breadboard": "기존 브레드보드 모듈", "dc-dc-2s": "2셀 배터리 + 5V DC–DC"}
LOG_FIELDS = (
    "t", "tick", "distance_mm", "z_mm", "ref_mm", "fan_cmd", "sensor_valid",
    "state", "pwm_hz", "target_distance_mm", "error_mm", "duty_clipped", "stop_reason", "fan_supply",
    "rise_rate_mm_s", "damping_pct",
)


def settings():
    return SimpleNamespace(supply="dc-dc-2s", rest_distance=499.2, stop_distance=DEMO_STOP_DISTANCE_MM,
                           lift_seconds=DEMO_LIFT_SECONDS, lift_duty=DEMO_LIFT_DUTY_PCT, hold_duty=77.0,
                           max_duty=DEMO_MAX_HOLD_PCT, kp=.19, kp_100mm=.17, kd=.098, kd_fall=.12)


def sample_slots(sample_count=None):
    start = next_sample = time.monotonic()
    for tick in count() if sample_count is None else range(sample_count):
        time.sleep(max(0, next_sample - time.monotonic()))
        sampled_at = time.monotonic()
        yield tick, sampled_at - start
        next_sample = max(start + (tick + 1) * PERIOD_S, sampled_at + MIN_TRIGGER_INTERVAL_S)


class DirectTrigger:
    """Keep the shared ECHO reader while avoiding queued PWM for one-shot TRIG."""

    def __init__(self, gpio):
        self.gpio = gpio
        self.gpio_read = gpio.gpio_read

    def tx_pulse(self, chip, pin, pulse_on, pulse_off, *, pulse_cycles):
        if pin != TRIG_GPIO or pulse_cycles != 1:
            raise ValueError("Only single sensor trigger pulses are supported")
        try:
            self.gpio.gpio_write(chip, pin, 1)
            end = time.monotonic_ns() + pulse_on * 1000
            while time.monotonic_ns() < end:
                pass
        finally:
            self.gpio.gpio_write(chip, pin, 0)


def sensor_sample(gpio, chip, edges):
    try:
        distance = read_distance_mm(DirectTrigger(gpio), chip, edges)
    except gpio.error:
        return None, "trigger_gpio_error"
    if distance is None:
        return None, "echo_high" if gpio.gpio_read(chip, ECHO_GPIO) else "sensor_missing"
    return distance, ""


RADIUS_MM = 22.0
LIVE_FIELDS = ("requested_mm", "trim_pct_points", "control_distance_mm",
               "drop_pending", "smoothing_pct_points", "bias_pct_points",
               "requested_center_mm", "center_mm")


def target_label(bottom):
    return f"목표 중심 {(bottom + RADIUS_MM)/10:g} cm · 아랫면 {bottom/10:g} cm"


def convert_live(value, *, from_distance=False):
    """Piecewise linear calibration for the bottom of the 44 mm ball."""
    low, mid, high = LIVE_CALIBRATION
    first = value >= mid[1] if from_distance else value <= mid[0]
    left, right = (low, mid) if first else (mid, high)
    x, y = (1, 0) if from_distance else (0, 1)
    return left[y] + (value - left[x]) * (right[y] - left[y]) / (right[x] - left[x])


def command():
    """Use the terminal's canonical line mode without Python read-ahead."""
    raw = os.read(sys.stdin.fileno(), 4096)
    line = raw.decode(errors="replace").strip().lower()
    if not raw or line == "exit":
        return "exit"
    try:
        cm = float(line)
        if cm == 0 or cm * 10 == RADIUS_MM:
            return 0.0
        if RADIUS_MM < cm * 10 <= 300:
            return cm * 10 - RADIUS_MM
    except ValueError:
        pass
    print("입력 무시 · 중심 높이 2.2~30 cm 또는 0, exit", flush=True)
    return None


def stable_rest(window, rest):
    if len(window) != SAMPLE_RATE_HZ or window[-1] is None:
        return False
    if abs(window[-1] - rest) > RETURN_BAND_MM:
        return False
    near = [d for d in window if d is not None and abs(d - rest) <= RETURN_BAND_MM]
    if len(near) < math.ceil(0.8 * SAMPLE_RATE_HZ):
        return False
    center = median(near)
    return sum(abs(d - center) <= 8.0 for d in near) >= math.ceil(0.8 * SAMPLE_RATE_HZ)


def record_trial(gpio, chip, edges, args, writer):
    lift_end = BEFORE_TICKS + round(args.lift_seconds * SAMPLE_RATE_HZ)
    early_handoff_tick = BEFORE_TICKS + round(MIN_EARLY_HANDOFF_S * SAMPLE_RATE_HZ)
    full_duty = DEMO_LIFT_DUTY_PCT
    full_duty_tick_limit = math.floor(STALL_TIMEOUT_S * SAMPLE_RATE_HZ)
    full_duty_ticks = 0
    floor_since = None
    previous_duty = 0.0
    empty_queue = gpio.tx_room(chip, FAN_GPIO, gpio.TX_PWM)
    previous_sample = None
    rate_samples = deque(maxlen=RATE_WINDOW_SAMPLES)
    pending_drop = False
    integral = 0.0
    last_valid = None
    start_distances = []
    recent_rest = deque(maxlen=SAMPLE_RATE_HZ)
    recovery_last_missing_tick = None
    fresh_sample = False
    launch_finished = False

    requested = reference = args.initial_height
    for tick, sampled_at in sample_slots():
        if select.select([sys.stdin], [], [], 0)[0]:
            value = command()
            if value in ("exit", 0):
                stop_fan(gpio, chip)
                reason = "exit" if value == "exit" else "rest"
                writer.writerow((f"{sampled_at:.6f}", tick, "", "", 0, 0, 0, "stop",
                                 PWM_HZ, "", "", 0, reason, args.supply, "", "", 0, 0, "", 0, 0, 0, "", ""))
                return reason
            if value is not None:
                if tick < BEFORE_TICKS:
                    reference = value
                elif value < reference and not launch_finished:
                    launch_finished = True
                    reference = value
                integral *= .6
                requested = value
                print(target_label(requested), flush=True)
        step = LIVE_REFERENCE_RATE_MM_S * PERIOD_S
        reference += max(-step, min(step, requested - reference))
        args.target_distance = convert_live(reference)

        distance, issue = sensor_sample(gpio, chip, edges)
        valid = distance is not None and math.isfinite(distance) and distance > 0
        raw_distance = control_distance = distance
        smoothing = 0.0
        bias = 0.0
        # A larger range means a falling ball. Defer only one isolated jump.
        # Never mask an approach to the sensor or use a substitute for missing data.
        pending_drop = bool(valid and launch_finished and previous_duty > 0
                            and not pending_drop and len(rate_samples) >= 2
                            and abs(rate_samples[-1][1] - rate_samples[-2][1]) <= 12
                            and distance - rate_samples[-1][1] > 25
                            and distance <= args.rest_distance + 40)
        if pending_drop:
            control_distance = rate_samples[-1][1]
        rise_rate = None
        if valid:
            rate_samples.append((sampled_at, control_distance))
            if len(rate_samples) == RATE_WINDOW_SAMPLES:
                earlier_time, earlier_distance = rate_samples[0]
                rise_rate = (earlier_distance - control_distance) / (sampled_at - earlier_time)
        else:
            rate_samples.clear()
        damping = None
        trim = 0.0
        state, duty, clipped, fault = "before", 0.0, False, ""
        error = distance - args.target_distance if valid else None
        if valid and tick >= BEFORE_TICKS and error <= LIVE_LAUNCH_HANDOFF_MM:
            launch_finished = True
        if tick >= lift_end or (tick >= early_handoff_tick and valid
                                and rise_rate is not None and rise_rate >= BRAKE_ENTRY_RATE_MM_S
                                and error <= min(EARLY_HANDOFF_DISTANCE_MM, LOOKAHEAD_S * rise_rate)):
            launch_finished = True
        if tick <= BEFORE_TICKS:
            recent_rest.append(distance if valid else None)
        if tick < BEFORE_TICKS:
            if valid:
                start_distances.append(distance)
        elif tick >= BEFORE_TICKS:
            recovering = recovery_last_missing_tick is not None
            if tick == BEFORE_TICKS and len(start_distances) < MIN_START_SAMPLES:
                fault = "starting_distance_missing"
                print(f"기동 취소 · 사전 측정 유효값 {len(start_distances)}/{BEFORE_TICKS}개", flush=True)
            elif tick == BEFORE_TICKS and not stable_rest(recent_rest, args.rest_distance):
                fault = "starting_distance_unstable"
                print("기동 취소 · 직전 1초간 하단 거리 불안정", flush=True)
            elif issue == "trigger_gpio_error":
                fault = issue
            elif (not valid and launch_finished and not recovering and last_valid is not None
                  and last_valid[0] > args.stop_distance + 30):
                state = "sensor_wait"
                recovery_last_missing_tick = tick
                fresh_sample = False
            elif not valid and recovering and tick <= recovery_last_missing_tick:
                state = "sensor_wait"
                fresh_sample = False
            elif not valid:
                fault = issue or "sensor_missing"
            elif distance <= args.stop_distance:
                fault = "upper_stop"
            elif distance > args.rest_distance + 40:
                fault = "distance_out_of_range"
            elif previous_sample is not None and sampled_at - previous_sample > MAX_SAMPLE_GAP_S:
                fault = "sample_delay"
            elif recovering and distance <= args.stop_distance + 30:
                fault = "sensor_recovery_near_upper"
            elif recovering and not fresh_sample:
                state = "sensor_wait"
                fresh_sample = True
            elif tick == BEFORE_TICKS and distance <= args.target_distance:
                fault = "ball_not_below_target_at_start"
            elif not launch_finished:
                state, duty = "lift", args.lift_duty
            else:
                recovery_last_missing_tick = None
                state = "hold"
                distance = control_distance
                error = distance - args.target_distance
                # Continuous velocity feedback during both approach and hold.
                speed = rise_rate or 0.0
                if rise_rate is not None:
                    t0, d0 = rate_samples[-2]
                    speed = .8 * rise_rate + .2 * (d0 - distance) / (sampled_at - t0)
                if (requested == reference and not pending_drop and
                        abs(speed) < 45 and rise_rate is not None and tick >= lift_end):
                    # Bound the correction rate even if the ball stalls far above target.
                    correction = .07 * PERIOD_S * max(-30., min(30., error))
                    integral = max(-6., min(5., integral + correction))
                bias = integral
                kd = args.kd_fall if speed < 0 else args.kd
                damping = -kd * speed
                # Preserve the normal gain while the reference ramps between targets.
                at_100mm = reference == requested and requested + RADIUS_MM == 100.0
                kp = args.kp_100mm if at_100mm else args.kp
                desired = args.hold_duty + kp * error + damping + bias
                if error > 65 and speed < 30:
                    desired = max(desired, 87.0)
                # Increase braking before reaching the physical upper limit.
                clearance = distance - args.stop_distance
                projected = clearance - .32 * max(0., speed)
                cap = min(args.max_duty, 55. + 1.25 * max(0., projected - 6.))
                if pending_drop:
                    cap = min(cap, previous_duty)
                duty, clipped = clamp(desired, 0., cap)
                trim = max(0., min(desired, args.max_duty) - duty)
                distance = raw_distance
                error = distance - args.target_distance

            if (state == "hold" and reference >= 15.0
                    and distance >= convert_live(8.0) and duty >= 85.0):
                if floor_since is None:
                    floor_since = sampled_at
                elif sampled_at - floor_since >= 1.0:
                    fault = "no_lift_at_high_duty"
            else:
                floor_since = None
            full_duty_ticks = full_duty_ticks + 1 if duty == full_duty else 0
            if full_duty_ticks > full_duty_tick_limit:
                fault = "full_duty_timeout"
            if duty > 0 and not fault:
                if gpio.tx_room(chip, FAN_GPIO, gpio.TX_PWM) < max(1, empty_queue - 1):
                    fault = "pwm_backlog"
                else:
                    # Finite commands leave at most one active and one waiting burst.
                    try:
                        gpio.tx_pwm(chip, FAN_GPIO, PWM_HZ, duty, 0, PWM_CYCLES)
                    except gpio.error as pwm_error:
                        if "tx queue full" not in str(pwm_error).lower():
                            raise
                        fault = "fan_queue_full"
            if fault or duty == 0:
                stop_fan(gpio, chip)
            if fault:
                state, duty, clipped = "fault", 0.0, False

        height = None
        if valid:
            height = max(0.0, convert_live(distance, from_distance=True))
        writer.writerow((
            f"{sampled_at:.6f}", tick, f"{distance:.1f}" if valid else "",
            f"{height:.1f}" if valid else "", f"{reference:.1f}",
            f"{duty / 100:.5f}", int(valid), state, PWM_HZ, f"{args.target_distance:.1f}",
            f"{error:.1f}" if error is not None else "", int(clipped), fault or issue, args.supply,
            f"{rise_rate:.1f}" if rise_rate is not None else "",
            f"{damping:.4f}" if damping is not None else "",
            *((requested, f"{trim:.3f}" if not fault else "0",
               f"{control_distance:.1f}" if valid else "", int(pending_drop),
               f"{smoothing:.3f}" if not fault else "0",
               f"{bias:.3f}" if not fault else "0")),
            requested + RADIUS_MM, f"{height + RADIUS_MM:.1f}" if valid else "",
        ))
        if fault:
            return fault
        previous_duty = duty
        if valid:
            last_valid = control_distance, rise_rate
        previous_sample = sampled_at
    return ""


def run(gpio, args, output):
    edges = Queue()

    def on_echo(_chip, _line, level, timestamp):
        edges.put((level, timestamp))

    with ExitStack() as cleanup:
        chip = gpio.gpiochip_open(0)
        fan_claimed = False

        def restore_low():
            if fan_claimed:
                subprocess.run(["pinctrl", "set", str(FAN_GPIO), "op", "dl"], check=True)

        cleanup.callback(restore_low)
        cleanup.callback(gpio.gpiochip_close, chip)
        gpio.gpio_claim_output(chip, FAN_GPIO, 0)
        fan_claimed = True
        cleanup.callback(stop_fan, gpio, chip)
        gpio.gpio_claim_output(chip, TRIG_GPIO, 0)
        gpio.gpio_claim_alert(chip, ECHO_GPIO, gpio.BOTH_EDGES)
        echo = gpio.callback(chip, ECHO_GPIO, gpio.BOTH_EDGES, on_echo)
        cleanup.callback(echo.cancel)

        if gpio.gpio_read(chip, FAN_GPIO) != 0:
            raise RuntimeError("GPIO13 LOW를 확인하지 못했습니다.")
        print(f"GPIO13 LOW · 팬 전원 선택: {SUPPLY_LABELS[args.supply]}", flush=True)
        print("공 중심 높이 2.2~30 cm · 0 또는 2.2는 팬 정지 · exit은 종료", flush=True)
        while True:
            print("대기 중 · 팬 OFF", flush=True)
            value = command()
            if value == "exit":
                return
            if not value:
                continue
            args.initial_height = value
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S-%f")
            path = output / f"{stamp}-dc-dc-2s-demo.csv"
            print(target_label(value) + " · 하단 3초 확인 후 자동 기동", flush=True)
            print(f"CSV {path}", flush=True)
            with path.open("x", encoding="utf-8", newline="", buffering=1) as stream:
                writer = csv.writer(stream)
                writer.writerow(LOG_FIELDS + LIVE_FIELDS)
                result = record_trial(gpio, chip, edges, args, writer)
            if result != "rest":
                return result


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    if not sys.stdin.isatty():
        print("대화형 터미널에서 실행하세요.", file=sys.stderr)
        return 2
    import lgpio
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupt)
    logs = Path.home() / "ball-height-control-logs"
    logs.mkdir(exist_ok=True)
    try:
        result = run(lgpio, settings(), logs)
    except (KeyboardInterrupt, EOFError):
        return 130
    if result and result != "exit":
        print(f"보호 정지 · {result}", file=sys.stderr)
        return 1
    print("팬 정지 · 종료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
