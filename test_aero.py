import csv
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import aero


class FakeHand:
    def __init__(self, port):
        self.port = port
        self.closed = False
        self.calls = 0

    def get_actuator_currents(self):
        self.calls += 1
        return [0, None, -6.5, 13, 26, 52, 78]

    def get_actuator_temperatures(self):
        return [31, 32, 33, 34, 35, 36, 37] if self.calls == 1 else None

    def close(self):
        self.closed = True


class Telemetry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "sample.csv"

    def sample(self):
        with redirect_stdout(io.StringIO()), self.path.open("w", newline="") as f:
            aero.record(FakeHand("mock"), f, 2, 5, clock=iter([0, 0, .01, .02, .03,
                        .2, .21, .22]).__next__, sleep=lambda _: None)
        return aero.load(self.path)

    def test_zero_negative_missing(self):
        data = self.sample()
        row = data["frames"][0]
        self.assertEqual(row[2][:3], [0, None, -6.5])
        self.assertEqual(row[4][:3], ["ok", "missing", "ok"])
        self.assertEqual(aero.summarize(data, 2)["mean_abs_mA"], 6.5)
        self.assertEqual(aero.summarize(data, 0)["current_valid"], 2)
        self.assertIsNone(aero.summarize(data, 1)["peak_abs_mA"])

    def test_two_completion_times(self):
        a, b = self.sample()["frames"]
        self.assertEqual(a[:2], [.01, .02])
        self.assertEqual(b[:2], [.21, .22])

    def test_no_frame(self):
        data = self.sample()
        self.assertEqual(data["frames"][1][5], ["no_frame"]*7)
        self.assertEqual(data["frames"][1][2][2], -6.5)
        self.assertEqual(aero.summarize(data, 0)["temperature_valid"], 1)
        self.assertIsNone(aero.summarize(data, 0)["last_minus_first_C"])

    def test_bad_values(self):
        self.assertEqual(aero.decode([1, 2]), [(None, "invalid")]*7)
        raw = [float("nan"), True, "bad", 4, float("inf"), 0, None]
        self.assertEqual([s for _, s in aero.decode(raw)],
                         ["invalid", "invalid", "invalid", "ok", "invalid", "ok", "missing"])

    def test_oversized_integer_isolated(self):
        got = aero.decode([10**400, -10**400, 0, -7, None, 2, 3])
        self.assertEqual(got[:2], [(None, "invalid")]*2)
        self.assertEqual(got[2:4], [(0, "ok"), (-7, "ok")])

    def test_partial_no_frame_rejected(self):
        self.sample()
        original = self.path.read_text()
        for field in ("0,ok", "31,ok"):
            self.path.write_text(original.replace(","+field, ",,no_frame", 1))
            with self.assertRaisesRegex(ValueError, "no_frame"):
                aero.load(self.path)

    def test_current_no_frame_and_zero_temperature(self):
        with self.path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(aero.HEADER)
            aero.write_frame(writer, "simulated", 0, "", 0, .01, None, [0]*7)
        row = aero.load(self.path)["frames"][0]
        self.assertEqual(row[2:], [[None]*7, [0]*7, ["no_frame"]*7, ["ok"]*7])

    def test_disconnect_keeps_complete_frames(self):
        class Drop(FakeHand):
            def get_actuator_temperatures(self):
                if self.calls == 2:
                    raise OSError("disconnected")
                return super().get_actuator_temperatures()
        device = Drop("mock")
        with self.assertRaises(OSError), redirect_stdout(io.StringIO()):
            aero.capture(self.path, "mock", 4, 20, factory=lambda port: device)
        self.assertTrue(device.closed)
        self.assertEqual(len(aero.load(self.path)["frames"]), 1)

    def test_capture_closes_and_refuses_overwrite(self):
        hand = FakeHand("mock")
        with redirect_stdout(io.StringIO()):
            aero.capture(self.path, "mock", 1, 5, factory=lambda port: hand)
        self.assertTrue(hand.closed)
        with self.assertRaises(FileExistsError):
            aero.capture(self.path, "mock", 2, 5, factory=FakeHand)
        self.assertEqual(len(aero.load(self.path)["frames"]), 1)

    def test_truncated(self):
        self.sample()
        self.path.write_text("\n".join(self.path.read_text().splitlines()[:-1]))
        with self.assertRaisesRegex(ValueError, "末帧"):
            aero.load(self.path)

    def test_bad_csv(self):
        self.sample()
        original = self.path.read_text()
        for problem in (original.replace(",0,ok,", ",,ok,", 1),
                        original.replace("0.21,0.22", "0.01,0.22"),
                        original.replace("0.01,0.02,1,", "0.01,0.02,0,", 1),
                        original.replace("31,ok", "nan,ok", 1)):
            with self.assertRaises(ValueError):
                self.path.write_text(problem)
                aero.load(self.path)

    def test_one_file(self):
        self.sample()
        with redirect_stdout(io.StringIO()):
            aero.report([self.path], self.root)
        with (self.root / "summary.csv").open() as f:
            self.assertEqual(len(list(csv.DictReader(f))), 7)
        self.assertNotIn("__RUNS__", (self.root / "replay.html").read_text(encoding="utf-8"))

    def test_demo_compare(self):
        b = self.root / "b.csv"
        aero.simulate(self.path, 0)
        aero.simulate(b, 1)
        with redirect_stdout(io.StringIO()):
            aero.report([self.path, b], self.root)
        with (self.root / "summary.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 14)
        self.assertEqual(rows[0]["temperature_valid"], "576")
        self.assertEqual(rows[7]["temperature_valid"], "566")
        self.assertEqual(rows[7]["current_valid"], "576")
        self.assertEqual(rows[13]["current_valid"], "601")

    def test_mixed_sources_rejected(self):
        self.sample()
        b = self.root / "b.csv"
        aero.simulate(b, 1)
        with self.assertRaisesRegex(ValueError, "分开"):
            aero.report([self.path, b], self.root)


if __name__ == "__main__":
    unittest.main()
