from collections import Counter
from contextlib import redirect_stderr
from itertools import permutations
from pathlib import Path
from queue import Queue, Empty
from types import SimpleNamespace
import io
import json
import tempfile
import time
import unittest

from scripts.record_manual import (COLLECTION, COLORS, SHORT_COLORS, SINGLE_VERSION,
                                   parse_args, remaining_slots, single_plan)
from scripts.tx_observer import TxObserver


class SingleColorTest(unittest.TestCase):
    def test_plan(self):
        for flag, color in SHORT_COLORS.items():
            args = parse_args(["--color", flag, "--preview"])
            self.assertEqual(args.save_path, COLLECTION / color)
            self.assertTrue(args.auto_resume)
            self.assertEqual(args.per_color, 60)
            self.assertFalse(args.live)
            for n in (1, 5, 10, 15):
                plan = single_plan(color, n)
                self.assertEqual([r["left_to_right"] for r in plan[::n]][:4],
                                 ["红黄蓝", "蓝黄红", "红蓝黄", "蓝红黄"])
                self.assertEqual(Counter(r["left_to_right"] for r in plan),
                                 {"".join(p): n for p in permutations("红黄蓝")})
                self.assertEqual(Counter(r["target_position"] for r in plan),
                                 {p: n*2 for p in "左中右"})
                for i, row in enumerate(plan):
                    self.assertIn(f"the {color} milk carton", row["task"])
                    self.assertEqual(row["color"], color)
                    self.assertEqual(row["slot"], i+1)
                    self.assertEqual(row["round_in_layout"], i % n + 1)
                    self.assertEqual(row["left_to_right"]["左中右".index(row["target_position"])], COLORS[color])

    def test_bounds(self):
        for extra in (["--start-at", "61"], ["--start-at", "0"], ["--rounds", "0"],
                      ["--per-color", "20"], ["--live", "--preview"]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                parse_args(["--color", "y", *extra])
        self.assertFalse(parse_args(["--color", "r", "--start-at", "8"]).auto_resume)

    def test_resume_and_expansion(self):
        plan = single_plan("yellow", 10)
        rows = [dict(r, frames=500, outcome="pending_review") for r in plan]
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            def write(name, items, **kwargs):
                path = parent / name / "meta/piper_capture.json"
                path.parent.mkdir(parents=True)
                meta = dict(color="yellow", synthetic=False, plan_version=SINGLE_VERSION,
                            episodes=items, finished_at="now")
                meta.update(kwargs)
                path.write_text(json.dumps(meta))
            write("sim", rows, synthetic=True)
            write("open", rows, finished_at=None)
            write("bad", rows, finalize_error="write failed")
            write("rejected", [dict(rows[9], quality_status="excluded"), dict(rows[10], outcome="failure")])
            write("a", rows[:9])
            write("dup", rows[:3])
            with redirect_stderr(io.StringIO()):
                self.assertEqual(remaining_slots(plan, parent, "yellow"), plan[9:])
                write("b", rows[9:])
                self.assertEqual(remaining_slots(plan, parent, "yellow"), [])
                more = remaining_slots(single_plan("yellow", 15), parent, "yellow")
            self.assertEqual(len(more), 30)
            self.assertEqual([r["round_in_layout"] for r in more], list(range(11, 16))*6)


class MockBus:
    def __init__(self):
        self.q = Queue()

    def recv(self, timeout):
        try:
            return self.q.get(timeout=timeout)
        except Empty:
            return None

    def shutdown(self):
        pass


class ObserverTest(unittest.TestCase):
    def test_window_and_direction(self):
        bus = MockBus()
        can = SimpleNamespace(Bus=lambda **kwargs: bus)
        observer = TxObserver(can, "mock", [0x155])
        self.addCleanup(observer.close)
        observer.begin()
        t = observer.start_ns
        for code, offset, rx in [(0x155, -1, False), (0x159, 1, True),
                                 (0x155, 2, False), (0x156, 3, False), (0x157, 4, False),
                                 (0x159, 5, False), (0x159, 9, False)]:
            bus.q.put(SimpleNamespace(timestamp=(t+offset*10**6)/1e9, is_rx=rx, is_error_frame=False,
                                      is_remote_frame=False, arbitration_id=code, data=bytes(8)))
        deadline = time.monotonic()+1
        while len(observer.events) < 5 and time.monotonic() < deadline:
            time.sleep(0.01)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = observer.finish(root, 0, [(0, 0, t-1, t+4500000), (0, 0, t+1, t+6000000)])
            self.assertEqual(result["events"], 4)
            self.assertEqual(result["first_frame_with_all_ids"], 1)
            self.assertEqual(result["pre_start_target_frames"], 1)
            self.assertEqual(len((root/result["path"]).read_text().splitlines()), 4)
            observer.begin()
            self.assertIsNone(observer.finish(root, 1, [(0, 0, t, t)])["first_frame_with_all_ids"])


class SampleTest(unittest.TestCase):
    def test_balanced_training_only(self):
        from scripts.sample_boxes import select_episodes
        rows = [dict(session_id=c, episode_id=str(s["slot"]), color=c, layout_id=s["planned_layout"],
                     quality_status="accepted", training_use="supervision", split_role="train_demo",
                     outcome="success", synthetic=False) for c in COLORS for s in single_plan(c, 10)]
        rows.extend([dict(rows[0], split_role="val"), dict(rows[0], synthetic=True),
                     dict(rows[0], quality_status="excluded"), dict(rows[0], outcome="failure")])
        sample = select_episodes(rows, 5, 42)
        self.assertEqual(sample, select_episodes(reversed(rows), 5, 42))
        self.assertEqual(len(sample), 90)
        self.assertEqual(set(Counter((r["color"], r["layout_id"]) for r in sample).values()), {5})
        with self.assertRaises(ValueError):
            select_episodes(rows, 11, 42)
        with self.assertRaises(ValueError):
            select_episodes(rows + [rows[0]], 5, 42)
