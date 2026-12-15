"""Offline checks using the controller and simulated measurements."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from tools import ball_height_control as ctrl
from tools.analyze_height_control import audit


class DemoTests(unittest.TestCase):
    def simulate(self, initial, events, distance):
        gpio = Mock(TX_PWM=0, BOTH_EDGES=3)
        gpio.tx_room.return_value = 10
        gpio.gpio_read.return_value = 0
        commands = []
        gpio.tx_pwm.side_effect = lambda *a: commands.append(a[3])
        keys = list(initial)
        clock = [0]

        def slots():
            for i in range(800):
                clock[0] = i
                keys.extend(events.get(i, []))
                yield i, i / 10
            self.fail("exit not processed")

        def read(*_):
            d = distance(clock[0])
            return d, "" if d else "sensor_missing"

        fake_os = Mock()
        fake_os.read.side_effect = lambda *_: keys.pop(0).encode()
        poll = Mock()
        poll.select.side_effect = lambda *_: ([1] if keys else [], [], [])
        with TemporaryDirectory() as folder, patch("builtins.print"), patch.multiple(
                ctrl, os=fake_os, select=poll, subprocess=Mock(),
                sys=Mock(), sample_slots=slots, sensor_sample=read,
                stop_fan=lambda *_: commands.append(0)):
            result = ctrl.run(gpio, ctrl.settings(), Path(folder))
            rows = []
            for file in sorted(Path(folder).glob("*.csv")):
                with file.open(encoding="utf-8") as stream:
                    rows.extend(csv.DictReader(stream))
        self.assertEqual(commands[-1], 0)
        return result, rows, commands

    def test_gain_selection(self):
        for cm, gain in [(10, .17), (15, .19)]:
            def distance(i):
                return 499.2 if i < 33 else ctrl.convert_live(cm * 10 - 27)
            _, rows, _ = self.simulate([str(cm)], {100: ["exit"]}, distance)
            row = rows[95]
            self.assertEqual(row["state"], "hold")
            measured = 100 * float(row["fan_cmd"]) - float(row["bias_pct_points"])
            self.assertAlmostEqual(measured, 77 + gain * float(row["error_mm"]), delta=.02)

    def test_idle(self):
        _, _, pwm = self.simulate(["nan", "-1", "1", "31", "2.2", "exit"], {}, lambda _: 499)
        self.assertFalse(any(pwm))

    def test_targets(self):
        def distance(i):
            index = sum(i >= k for k in (140, 260, 380))
            return 499.2 if i < 33 else ctrl.convert_live([78, 178, 278, 128][index])
        result, rows, pwm = self.simulate(["10"], {140:["20"], 260:["30"], 380:["15"],
                                           500:["bad"], 700:["exit"]}, distance)
        self.assertEqual(result, "exit")
        self.assertEqual(len(rows), 701)
        self.assertGreater(len(set(pwm)), 2)
        self.assertTrue(all(float(x["fan_cmd"]) == 0 for x in rows[:30]))
        self.assertTrue(all(0 <= float(x["fan_cmd"]) <= .9 for x in rows if x["state"] == "hold"))
        for tick, target in zip([139, 259, 379, 699], [100, 200, 300, 150]):
            row = rows[tick]
            for key in ["requested_center_mm", "center_mm"]:
                self.assertEqual(float(row[key]), target)
            for key in ["ref_mm", "z_mm"]:
                self.assertEqual(float(row[key]), target - 22)

    def test_stops(self):
        for value, reason in [(180, "upper_stop"), (None, "sensor_missing"),
                              (499, "no_lift_at_high_duty")]:
            result, rows, _ = self.simulate(["30"], {}, lambda i: 499 if i < 45 else value)
            self.assertEqual(result, reason)
            self.assertEqual(float(rows[-1]["fan_cmd"]), 0)
        _, rows, _ = self.simulate(["10"], {12:["0", "exit"]}, lambda _: 499)
        self.assertEqual(rows[-1]["stop_reason"], "rest")

    def test_conversion(self):
        for h in range(301):
            self.assertAlmostEqual(ctrl.convert_live(ctrl.convert_live(h), from_distance=True), h)

    def test_missing_tick(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.csv"
            path.write_text("t,tick\n0,0\n0.1,2\n")
            self.assertEqual(audit(path), "VOID")
