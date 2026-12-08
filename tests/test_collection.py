import csv
import hashlib
import json
import select
import signal
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch

from scripts.record_episode import FAKE_META, FRAME_COUNT, main
from src.fake_device import FAKE_LIMITS, FAKE_TARGET, FakeTransport, sample
from src.hardware_adapter import (
    AXES, CAMERAS, STREAMS, MotionGate, Permit, SendResult, StopResult, Timing, TxFrame,
    assemble_state,
)
from src.recorder import Recorder


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


class StopObservableTransport(FakeTransport):
    def __init__(self):
        super().__init__()
        self.stopped = Event()

    def stop(self):
        stop = super().stop()
        self.stopped.set()
        return stop


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.transport = StopObservableTransport()

    def recorder(self, *, dry_run=False, limits=FAKE_LIMITS, timing=None):
        timing = timing or Timing(dict.fromkeys(STREAMS, 2_000_000_000), 100_000_000, 5_000_000)
        gate = MotionGate(self.transport, timing, dry_run=dry_run, limits=limits)
        self.addCleanup(gate.close, "test_cleanup")
        return Recorder(self.root, FAKE_META, {}, gate)

    def permit(self, recorder, *, episode="fake_0001", ttl_ns=1_000_000_000, supervisor="fake"):
        return Permit("fake_session", episode, recorder.gate.clock() + ttl_ns, supervisor, "fake site")

    def start(self, recorder, *, arm=True):
        sample(recorder, self.transport, 0)
        recorder.start()
        if arm:
            recorder.arm(self.permit(recorder))

    def completion(self, recorder):
        return json.loads((recorder.final_dir / "completion.json").read_text())

    def assert_aborted(self, recorder, reason, calls=1):
        completion = self.completion(recorder)
        self.assertEqual(completion["outcome"], "aborted")
        self.assertEqual(completion["terminal_phase"], "ABORTED")
        self.assertEqual(completion["abort_reason"], reason)
        self.assertEqual(self.transport.stop_calls, calls)
        self.assertFalse(recorder.partial_dir.exists())
        return completion

    def test_refuses_start_without_cameras(self):
        with self.recorder() as recorder:
            with self.assertRaisesRegex(RuntimeError, "not ready"):
                recorder.start()
            with self.assertRaisesRegex(RuntimeError, "arm refused"):
                recorder.arm(self.permit(recorder))
        self.assert_aborted(recorder, "not_ready", calls=0)

    def test_refuses_dry_run_and_incomplete_permits(self):
        for index, dry, limits, permit_args in (
            (0, True, FAKE_LIMITS, {}),
            (1, False, None, {}),
            (2, False, FAKE_LIMITS, {"episode": "other"}),
            (3, False, FAKE_LIMITS, {"ttl_ns": -1_000_000}),
            (4, False, FAKE_LIMITS, {"supervisor": ""}),
        ):
            with self.subTest(index=index):
                old_root, self.root = self.root, self.root / str(index)
                try:
                    with self.recorder(dry_run=dry, limits=limits) as recorder:
                        self.start(recorder, arm=False)
                        with self.assertRaisesRegex(RuntimeError, "arm refused"):
                            recorder.arm(self.permit(recorder, **permit_args))
                        row = recorder.command(FAKE_TARGET)
                        self.assertFalse(row["sent"])
                finally:
                    self.root = old_root
        self.assertEqual(self.transport.sent_targets, [])
        self.assertEqual(self.transport.stop_calls, 0)

    def test_invalid_dimension_and_nan_are_sealed(self):
        root = self.root
        for index, invalid in enumerate(((0,) * 6, (float("nan"),) * 7)):
            with self.subTest(index=index):
                self.root = root / str(index)
                with self.recorder() as recorder:
                    self.start(recorder)
                    self.assertFalse(recorder.command(invalid)["sent"])
                    self.assertIsNone(recorder.gate.claim())
                self.assertEqual(self.completion(recorder)["abort_reason"], "invalid_command")
        self.assertEqual(self.transport.stop_calls, 2)
        self.assertFalse(self.transport.sent_targets)

    def test_expired_follower_packet_is_not_assembled(self):
        with self.recorder() as recorder:
            self.start(recorder)
            old = self.transport.packets["joints_12"]
            self.transport.packets["joints_12"] = replace(old, receive_ns=old.receive_ns - 3_000_000_000)
            with self.assertRaisesRegex(ValueError, "expired"):
                recorder.follower()
        completion = self.assert_aborted(recorder, "invalid_follower_state")
        self.assertTrue(completion["stop"]["feedback_confirmed"])
        rows = read_rows(recorder.final_dir / "follower_state.jsonl")
        self.assertFalse(rows[-1]["valid"])

    def test_unexpected_controller_mode_trips_stop(self):
        with self.recorder() as recorder:
            self.start(recorder)
            status = self.transport.packets["status"]
            self.transport.packets["status"] = replace(status, mode="unexpected")
            with self.assertRaisesRegex(ValueError, "mode/status"):
                recorder.follower()
        self.assert_aborted(recorder, "invalid_follower_state")

    def test_snapshot_rejects_skew_and_missing_groups(self):
        with self.recorder() as recorder:
            sample(recorder, self.transport, 0)
            packets = dict(self.transport.packets)
            now = recorder.gate.clock()
            with self.assertRaisesRegex(ValueError, "skew"):
                assemble_state(packets, now, 2_000_000_000, 0)
            packets.pop("gripper")
            with self.assertRaisesRegex(ValueError, "packet groups"):
                assemble_state(packets, now, 2_000_000_000, 100_000_000)

    def test_camera_error_and_recovery_cannot_rearm_or_dispatch_pending(self):
        with self.recorder() as recorder:
            self.start(recorder)
            self.assertTrue(recorder.gate.queue(FAKE_TARGET))
            recorder.frame("wrist", recorder.gate.clock(), error="camera disappeared")
            recorder.frame("wrist", recorder.gate.clock())
            with self.assertRaisesRegex(RuntimeError, "arm refused"):
                recorder.arm(self.permit(recorder))
            self.assertIsNone(recorder.gate.claim())
            self.assertFalse(recorder.command(FAKE_TARGET)["sent"])
        self.assert_aborted(recorder, "camera_wrist_error")
        with (recorder.final_dir / "wrist_frames.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual([row["frame_id"] for row in rows], ["0", "1", "2"])
        self.assertEqual([row["video_index"] for row in rows], ["0", "null", "1"])
        self.assertFalse(self.transport.sent_targets)

    def test_independent_watchdog_detects_silent_camera(self):
        timing = Timing(dict.fromkeys(STREAMS, 2_000_000_000) | {"fixed": 80_000_000},
                        100_000_000, 5_000_000)
        with self.recorder(timing=timing) as recorder:
            self.start(recorder)
            self.assertTrue(self.transport.stopped.wait(1))
        self.assert_aborted(recorder, "stale_fixed")

    def test_independent_watchdog_stops_during_stalled_send_after_link_loss(self):
        timing = Timing(dict.fromkeys(STREAMS, 2_000_000_000) | {"link": 80_000_000},
                        100_000_000, 5_000_000)
        def stalled_send(target, cancelled):
            self.assertTrue(self.transport.stopped.wait(1))
            self.assertTrue(cancelled.is_set())
            return SendResult(False, (), "fake send cancelled by local stop")
        self.transport.send_target = stalled_send
        with self.recorder(timing=timing) as recorder:
            self.start(recorder)
            row = recorder.command(FAKE_TARGET)
            self.assertFalse(row["sent"])
        self.assert_aborted(recorder, "stale_link")

    def test_independent_watchdog_detects_expired_permit(self):
        with self.recorder() as recorder:
            self.start(recorder, arm=False)
            recorder.arm(self.permit(recorder, ttl_ns=80_000_000))
            self.assertTrue(self.transport.stopped.wait(1))
        self.assert_aborted(recorder, "permit_expired")

    def test_late_heartbeat_cannot_extend_a_stale_lease_before_next_poll(self):
        class Clock:
            now = 1_000_000_000

            def __call__(self):
                self.now += 1
                return self.now

        clock = Clock()
        timing = Timing(dict.fromkeys(STREAMS, 5_000_000_000) | {"link": 500_000_000},
                        100_000_000, 500_000_000)
        gate = MotionGate(self.transport, timing, dry_run=False, limits=FAKE_LIMITS, clock=clock)
        self.addCleanup(gate.close, "test_cleanup")
        with Recorder(self.root, FAKE_META, {}, gate) as recorder:
            self.start(recorder)
            clock.now += 501_000_000
            with self.assertRaisesRegex(ValueError, "stream gap"):
                recorder.heartbeat(clock())
            self.assertFalse(recorder.command(FAKE_TARGET)["sent"])
        self.assert_aborted(recorder, "stale_link")

    def test_send_exception_reports_unknown_and_stops(self):
        def send(target, cancelled):
            raise OSError("fake driver disconnected mid-send")
        self.transport.send_target = send
        with self.recorder() as recorder:
            self.start(recorder)
            row = recorder.command(FAKE_TARGET)
            self.assertIsNone(row["sent"])
            self.assertIn("disconnected", row["send_result"]["error"])
        self.assert_aborted(recorder, "send_failed")

    def test_unresponsive_stop_is_sealed_as_unconfirmed(self):
        entered, release = Event(), Event()

        def blocked_stop():
            self.transport.stop_calls += 1
            entered.set()
            release.wait(1)
            return StopResult(True, {"status": "fake late"}, feedback_confirmed=True)

        self.transport.stop = blocked_stop
        limits = replace(FAKE_LIMITS, stop_timeout_ns=100_000_000)
        try:
            with self.recorder(limits=limits) as recorder:
                self.start(recorder)
            self.assertTrue(entered.is_set())
            report = self.assert_aborted(recorder, "stop_unconfirmed")["stop"]
            self.assertFalse(report["within_timeout"])
        finally:
            release.set()

    def test_partial_send_failure_preserves_protocol_and_stops(self):
        self.transport.send_target = lambda target, cancelled: SendResult(
            False, (TxFrame(self.transport.clock(), 7, "ab", "fake_partial"),), "fake failure")
        with self.recorder() as recorder:
            self.start(recorder)
            row = recorder.command(FAKE_TARGET)
            self.assertIsNone(row["sent"])
            self.assertFalse(row["send_result"]["ok"])
        self.assert_aborted(recorder, "send_failed")
        rows = read_rows(recorder.final_dir / "raw_can.jsonl")
        self.assertEqual(rows[-1]["direction"], "tx")
        self.assertEqual(rows[-1]["send_result"], "fake_partial")

    def test_stop_failure_is_reported_without_claiming_confirmation(self):
        def stop():
            self.transport.stop_calls += 1
            return StopResult(False, {"status": "unknown"})
        self.transport.stop = stop
        with self.recorder() as recorder:
            self.start(recorder)
        report = self.assert_aborted(recorder, "stop_unconfirmed")["stop"]
        self.assertFalse(report["ok"])
        self.assertFalse(report["feedback_confirmed"])

    def test_manual_takeover_revokes_permit(self):
        with self.recorder() as recorder:
            self.start(recorder)
            recorder.control_source("human_correction")
            self.assertFalse(recorder.command(FAKE_TARGET)["sent"])
        self.assert_aborted(recorder, "human_takeover")
        self.assertIn("takeover", [row["event"] for row in read_rows(recorder.final_dir / "events.jsonl")])

    def test_transient_disk_failure_still_stops_and_seals(self):
        original_open = Path.open
        failed = False
        def fail_once(path, mode="r", *args, **kwargs):
            nonlocal failed
            if path.name == "events.jsonl" and mode == "a" and not failed:
                failed = True
                raise OSError("fake ENOSPC before send")
            return original_open(path, mode, *args, **kwargs)

        with self.assertRaisesRegex(OSError, "fake ENOSPC"):
            with self.recorder() as recorder:
                self.start(recorder)
                with patch.object(Path, "open", fail_once):
                    recorder.command(FAKE_TARGET)
        completion = self.assert_aborted(recorder, "disk_write_failed")
        self.assertEqual(completion["integrity"], "incomplete")
        self.assertFalse(self.transport.sent_targets)

    def test_permanent_disk_failure_preserves_partial_and_stops(self):
        recorder = self.recorder()
        recorder.__enter__()
        self.start(recorder)
        with patch.object(Path, "open", side_effect=OSError("fake permanent ENOSPC")):
            with self.assertRaisesRegex(OSError, "permanent"):
                recorder.finish()
        self.assertTrue(recorder.partial_dir.is_dir())
        self.assertFalse(recorder.final_dir.exists())
        self.assertEqual(self.transport.stop_calls, 1)
        with self.assertRaises(FileExistsError):
            self.recorder()

    def test_process_exit_seals_and_stops(self):
        with self.assertRaises(SystemExit):
            with self.recorder() as recorder:
                self.start(recorder)
                raise SystemExit(4)
        self.assert_aborted(recorder, "process_exit")

    def test_duplicate_episode_cannot_overwrite_sealed_or_active_run(self):
        with self.recorder() as recorder:
            with self.assertRaises(FileExistsError):
                self.recorder()
        meta = (recorder.final_dir / "meta.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.recorder()
        self.assertEqual(meta, (recorder.final_dir / "meta.json").read_bytes())

    def test_sigterm_from_os_seals_child_episode(self):
        child_script = """
import signal, sys
from pathlib import Path
from scripts.record_episode import FAKE_META, _interrupted
from src.fake_device import FakeTransport, FAKE_TIMING, FAKE_LIMITS, sample
from src.hardware_adapter import MotionGate, Permit
from src.recorder import Recorder
signal.signal(signal.SIGTERM, _interrupted)
transport = FakeTransport()
gate = MotionGate(transport, FAKE_TIMING, dry_run=False, limits=FAKE_LIMITS)
with Recorder(Path(sys.argv[1]), FAKE_META, {}, gate) as recorder:
    sample(recorder, transport, 0)
    recorder.start()
    recorder.arm(Permit("fake_session", "fake_0001", gate.clock() + 1_000_000_000, "fake", "fake"))
    print("ready", flush=True)
    signal.pause()
"""
        with subprocess.Popen([sys.executable, "-c", child_script, str(self.root)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 4)[0])
                self.assertEqual(child.stdout.readline().strip(), "ready")
                child.send_signal(signal.SIGTERM)
                _, errors = child.communicate(timeout=4)
            finally:
                if child.poll() is None:
                    child.kill()
            self.assertEqual(child.returncode, 143, errors)
        path = self.root / "fake_session/fake_0001/completion.json"
        completion = json.loads(path.read_text())
        self.assertEqual(completion["abort_reason"], "process_exit")
        self.assertTrue(completion["stop"]["feedback_confirmed"])


class CliTests(unittest.TestCase):
    def test_cli_writes_both_videos_and_never_uses_hardware(self):
        with tempfile.TemporaryDirectory() as directory:
            for dry in (True, False):
                with self.subTest(dry=dry):
                    output = Path(directory) / str(dry)
                    command = [sys.executable, "scripts/record_episode.py", "--output", str(output)]
                    if not dry:
                        command.append("--exercise-stop")
                    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=30)
                    evidence = json.loads(result.stdout)
                    self.assertEqual(evidence["sends"], 0 if dry else FRAME_COUNT - 1)
                    self.assertEqual(evidence["stops"], int(not dry))
                    path = Path(evidence["episode"])
                    meta = json.loads((path / "meta.json").read_text())
                    completion = json.loads((path / "completion.json").read_text())
                    self.assertTrue(meta["synthetic"])
                    self.assertEqual(meta["training_use"], "analysis_only")
                    self.assertEqual(completion["integrity"], "complete")
                    for role in CAMERAS:
                        self.assertEqual(completion["files"][f"{role}.mp4"]["rows"], FRAME_COUNT)
                    for name, info in completion["files"].items():
                        self.assertEqual(info["sha256"], hashlib.sha256((path / name).read_bytes()).hexdigest())
                    rows = read_rows(path / "commands.jsonl")
                    for row in rows:
                        self.assertEqual(tuple(sorted(row["intended_target"])), tuple(sorted(AXES)))
                        self.assertEqual(row["sent"], not dry)
                        if not dry:
                            self.assertLess(row["limited_target"]["joint_1"], row["intended_target"]["joint_1"])
                        else:
                            self.assertIsNone(row["host_send_start_ns"])
                    self.assertFalse(list(output.rglob("*.partial")))

    def test_cli_rejects_real_hardware_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            config.write_text('{"enable_motion": true}')
            with patch.object(sys, "stderr"):
                with self.assertRaises(SystemExit) as exc:
                    main(["--output", directory, "--config", str(config)])
            self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
