"""Hardware-free regression tests for the first HY-SRF05 CSV workflow."""

import contextlib
import csv
import io
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools import capture_hy_srf05


CHECKER = Path(__file__).resolve().parents[1] / "tools/check_sensor_log.py"
COLUMNS = ("t", "tick", "distance_mm", "sensor_valid")


class SensorLogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "capture.csv"

    def write_fixture(self, *, invalid=0, distance="300.0", omitted=(), include_tick=True):
        with self.path.open("w", newline="", encoding="utf-8") as stream:
            columns = COLUMNS if include_tick else ("t", "distance_mm", "sensor_valid")
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            for tick in range(100):
                if tick in omitted:
                    continue
                row = {
                    "t": f"{tick / 10:.1f}",
                    "distance_mm": "" if tick < invalid else distance,
                    "sensor_valid": 0 if tick < invalid else 1,
                }
                if include_tick:
                    row["tick"] = tick
                writer.writerow(row)

    def check(self, exit_code, *messages):
        result = subprocess.run(
            [sys.executable, "-B", str(CHECKER), str(self.path)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
        for message in messages:
            self.assertIn(message, result.stdout)
        return result.stdout

    def test_accepts_preregistered_boundaries(self):
        for boundary in ("270.0", "330.0"):
            with self.subTest(boundary=boundary):
                self.write_fixture(invalid=5, distance=boundary)
                self.check(0, "tick=yes", "SENSOR PASS", "valid=95/100")

    def test_insufficient_response_can_have_valid_timing(self):
        self.write_fixture(invalid=6)
        self.check(2, "tick=yes", "SENSOR FAIL", "valid=94/100")

    def test_distance_outside_band_fails(self):
        self.write_fixture(distance="330.1")
        self.check(2, "SENSOR FAIL", "median=330.1 mm")

    def test_nonfinite_distance_invalidates_csv(self):
        self.write_fixture(distance="nan")
        self.check(1, "VOID", "finite positive distance_mm")

    def test_missing_tick_column_invalidates_csv(self):
        self.write_fixture(include_tick=False)
        self.check(1, "VOID", "missing column(s): tick")

    def test_dropped_sample_invalidates_timing(self):
        self.write_fixture(omitted=(40,))
        stdout = self.check(1, "VOID", "tick does not advance")
        self.assertNotIn("SENSOR", stdout)

    def test_truncated_capture_invalidates_csv_even_with_consistent_timing(self):
        self.write_fixture(omitted=(99,))
        self.check(1, "VOID", "99 rows, expected 100")

    def test_mock_capture_keeps_timeout_row_and_passes_complete_check(self):
        pulses = 0
        elapsed = 0.0
        receive = None

        def sleep(seconds):
            nonlocal elapsed
            elapsed += seconds

        def callback(chip, line, flags, handler):
            nonlocal receive
            receive = handler
            return SimpleNamespace(cancel=lambda: None)

        def tx_pulse(chip, line, high, low, pulse_cycles):
            nonlocal pulses
            self.assertEqual((line, pulse_cycles), (17, 1))
            pulses += 1
            if pulses != 3:
                receive(chip, 18, 1, 1_000_000_000)
                receive(chip, 18, 0, 1_001_749_271)

        gpio = SimpleNamespace(
            BOTH_EDGES=3, gpiochip_open=lambda device: 0,
            gpiochip_close=lambda chip: None, gpio_read=lambda chip, line: 0,
            gpio_claim_output=lambda *args: None, gpio_claim_alert=lambda *args: None,
            callback=callback, tx_pulse=tx_pulse,
        )
        clock = SimpleNamespace(monotonic=lambda: elapsed, sleep=sleep)
        with (
            patch.dict(sys.modules, {"lgpio": gpio}),
            patch.object(sys, "argv", ["capture_hy_srf05.py", str(self.path)]),
            patch.object(capture_hy_srf05, "time", clock),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            capture_hy_srf05.main()
        with self.path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual((rows[2]["tick"], rows[2]["distance_mm"], rows[2]["sensor_valid"]),
                         ("2", "", "0"))
        self.check(0, "tick=yes", "SENSOR PASS", "valid=99/100", "median=300.0 mm")


if __name__ == "__main__":
    unittest.main()
