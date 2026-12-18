"""Offline unit tests for custom --task support and the 36-trial eval manager."""
from collections import Counter
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from scripts import check_c_rpc as rpc
from scripts import eval_20261218 as ev
from scripts import pi05_run

try:
    import av
except ImportError:
    av = None


class CustomTaskTests(unittest.TestCase):
    def test_validate_task_strict_vs_custom(self):
        std = rpc.TASKS[0]
        ood = "Grab the yellow drink box and drop it into the green container."
        rpc.validate_task(std, allow_custom_task=False)
        with self.assertRaises(ValueError):
            rpc.validate_task(ood, allow_custom_task=False)
        rpc.validate_task(ood, allow_custom_task=True)
        for bad in ("", "   ", "hello\nworld", "a" * 301):
            with self.assertRaises(ValueError):
                rpc.validate_task(bad, allow_custom_task=True)

    def test_pi05_run_resolve_config_and_dry_run(self):
        # Standard r/b/y preserves exact default behavior
        cfg_r = pi05_run.resolve_config(["r", "--execute", "--action-steps", "25", "can0", "111", "222"])
        self.assertEqual(cfg_r["task"], "Pick up the red milk carton and place it in the tray.")
        self.assertFalse(cfg_r["custom_task"])
        self.assertFalse(cfg_r["allow_custom_task"])
        self.assertNotIn("--allow-custom-task", pi05_run.server_command(allow_custom_task=False)[-1].strip().splitlines()[-1])

        # Custom mode with OOD prompt
        prompt = "Pick up the leftmost milk carton and place it in the tray."
        cfg_c = pi05_run.resolve_config([
            "custom", "--execute", "--task", prompt,
            "--out-dir", "/tmp/eval_test_runs", "--trial-id", "OOD-L3",
            "--action-steps", "25", "--max-seconds", "60",
            "--dry-run-config", "can0", "111", "222",
        ])
        self.assertEqual(cfg_c["task"], prompt)
        self.assertTrue(cfg_c["custom_task"])
        self.assertTrue(cfg_c["allow_custom_task"])
        self.assertTrue(cfg_c["folder"].name.startswith("OOD-L3_"))
        self.assertEqual(cfg_c["folder"].parent, Path("/tmp/eval_test_runs"))
        self.assertIn("--allow-custom-task", pi05_run.server_command(allow_custom_task=True)[-1].strip().splitlines()[-1])

        # Dry-run CLI never imports hardware/CAN and prints resolved task
        buf = io.StringIO()
        with patch("sys.stdout", buf):
            rc = pi05_run.main([
                "custom", "--execute", "--task", prompt,
                "--trial-id", "OOD-L3", "--dry-run-config", "can0", "111", "222",
            ])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["task"], prompt)
        self.assertTrue(parsed["allow_custom_task"])
        self.assertEqual(parsed["can_sends"], 0)

        # Custom mode without --task must error
        with self.assertRaises(SystemExit):
            pi05_run.resolve_config(["custom", "--execute", "can0", "111", "222"])


class Eval36ManagerTests(unittest.TestCase):
    def test_schedule_balance_all_plans(self):
        for plan, expected_id, expected_rep, expected_switches in (
            ("6perm18", 18, 2, 5),
            ("6perm", 27, 3, 8),
            ("3sym", 27, 3, 2),
        ):
            rows = ev.build_schedule(plan)
            self.assertEqual(len(rows), expected_id + 9)
            id_rows = [r for r in rows if r["分组(ID/OOD)"] == "ID"]
            ood_rows = [r for r in rows if r["分组(ID/OOD)"] == "OOD"]
            self.assertEqual(len(id_rows), expected_id)
            self.assertEqual(len(ood_rows), 9)
            self.assertEqual(ev.layout_switches(rows), expected_switches)

            # Perfect 3x3 color x position balance across all ID trials
            cell_counts = Counter((r["目标"], r["左中右布局"].index(r["目标"])) for r in id_rows)
            self.assertEqual(len(cell_counts), 9)
            self.assertEqual(set(cell_counts.values()), {expected_rep})

            if plan in ("6perm18", "6perm"):
                # Covers all 6 permutations and every 9-trial block is balanced
                self.assertEqual(len({r["左中右布局"] for r in id_rows}), 6)
                for start in range(0, expected_id, 9):
                    blk = id_rows[start:start + 9]
                    bc = Counter((r["目标"], r["左中右布局"].index(r["目标"])) for r in blk)
                    self.assertEqual(len(bc), 9)
                    self.assertEqual(set(bc.values()), {1})

            # Exact OOD IDs and prompts
            ood_map = {r["回合ID"]: r["实际下发指令"] for r in ood_rows}
            self.assertEqual(ood_map["OOD-L1"], "Grab the yellow drink box and drop it into the green container.")
            self.assertEqual(ood_map["OOD-L2"], "Put the blue box inside the tray.")
            self.assertEqual(ood_map["OOD-L3"], "Pick up the leftmost milk carton and place it in the tray.")
            self.assertEqual(ood_map["OOD-V2"], "Pick up the red soda can and place it in the tray.")

    def _make_synthetic_run(self, run_dir, task):
        run_dir.mkdir(parents=True)
        # Create minimal valid frames.csv, recording.json, pair_0.png, request_0.json, response_0.json, jsonl, mp4s
        if av is not None:
            for name in ("fixed", "wrist"):
                with av.open(str(run_dir / f"{name}.mp4"), "w") as container:
                    stream = container.add_stream("libx264", rate=30)
                    stream.width, stream.height = 64, 48
                    stream.pix_fmt = "yuv420p"
                    for i in range(3):
                        img = np.full((48, 64, 3), i * 40, dtype=np.uint8)
                        frame = av.VideoFrame.from_ndarray(img, format="rgb24")
                        for pkt in stream.encode(frame):
                            container.mux(pkt)
                    for pkt in stream.encode():
                        container.mux(pkt)
        else:
            for name in ("fixed", "wrist"):
                (run_dir / f"{name}.mp4").write_bytes(b"fake")

        with (run_dir / "frames.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["video_index", "capture_index", "pts_ms", "fixed_receive_ns", "wrist_receive_ns", "skew_ms"])
            for i in range(3):
                w.writerow([i, i, i * 33, 1000 + i, 1000 + i, 0.0])

        (run_dir / "recording.json").write_text(json.dumps({
            "task": task, "action_steps": 25, "nominal_fps": 30,
            "captured_pairs": 3, "written_pairs": 3, "queue_drops": 0,
            "max_receive_skew_ms": 0.0, "errors": [],
        }))
        Image.fromarray(np.zeros((48, 128, 3), dtype=np.uint8)).save(run_dir / "pair_0.png")
        (run_dir / "request_0.json").write_text(json.dumps({
            "run": "r1", "seq": 0, "pin": rpc.PIN,
            "observations": [{"frame": 0, "task": task, "state": [0.0] * 7}],
        }))
        (run_dir / "response_0.json").write_text(json.dumps({
            "id": "x", "pin": rpc.PIN, "server_ms": 510.5,
        }))
        with (run_dir / "piper_dp_20261218-18-00-00.jsonl").open("w") as f:
            f.write(json.dumps({"time": 100.0, "event": "start"}) + "\n")
            f.write(json.dumps({
                "time": 100.6, "event": "prediction", "chunk": 0,
                "inference_seconds": 0.55, "actions": [[0.1] * 7 for _ in range(50)],
            }) + "\n")
            f.write(json.dumps({
                "time": 101.0, "event": "command", "chunk": 0,
                "feedback_qpos": [0.0] * 7, "feedback_eef_state": [0.0] * 7,
                "raw": [0.1] * 7, "safe": [0.1] * 7,
                "chunk_blend_alpha": 0.25, "tracking_error": 0.01,
            }) + "\n")
            f.write(json.dumps({"time": 112.5, "event": "stop"}) + "\n")

    def test_init_command_inspect_record_no_overwrite_finalize(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = Path(tmp) / "eval_session"
            ev.init_session(sess, plan="6perm", action_steps=25, max_seconds=60)
            # Refuses to overwrite existing score.csv
            with self.assertRaises(FileExistsError):
                ev.init_session(sess)

            rows = ev.load_score(sess)
            meta = json.loads((sess / "session.json").read_text())
            cmd_id01 = ev.build_run_command(sess, rows[0], meta)
            self.assertIn("scripts/pi05_run.sh r --execute", cmd_id01)
            self.assertIn("--trial-id ID-01", cmd_id01)

            ood_l1 = next(r for r in rows if r["回合ID"] == "OOD-L1")
            cmd_l1 = ev.build_run_command(sess, ood_l1, meta)
            self.assertIn("scripts/pi05_run.sh custom --execute --task", cmd_l1)
            self.assertIn("Grab the yellow drink box", cmd_l1)

            # Synthetic run for OOD-L1
            run_dir = sess / "runs" / "OOD-L1_test"
            self._make_synthetic_run(run_dir, ood_l1["实际下发指令"])
            rep = ev.record_trial(
                sess, "OOD-L1", run_dir=run_dir,
                select=1, grasp=1, carry=1, place=1,
                outcome="成功", first_fail="无", takeover=0, note="smoke ok",
            )
            self.assertTrue(rep["ok"])
            self.assertAlmostEqual(rep["elapsed_s"], 12.5)
            self.assertEqual(rep["chunks"], 1)
            for csv_name in ("observations.csv", "actions.csv", "predictions.csv"):
                self.assertTrue((run_dir / csv_name).exists())

            # Strictly refuse overwriting an already-recorded trial!
            with self.assertRaises(ValueError):
                ev.record_trial(
                    sess, "OOD-L1", run_dir=run_dir,
                    select=0, grasp=0, carry=0, place=0,
                    outcome="失败", first_fail="选目标", takeover=0,
                )

            summary = ev.format_summary(sess)
            self.assertIn("1/36", summary)
            self.assertIn("OOD-L1", summary)

            fin = ev.finalize_session(sess)
            self.assertEqual(fin["checked_trials"], 1)
            self.assertFalse(fin["issues"])
            self.assertTrue((sess / "SHA256SUMS").exists())
            self.assertTrue((sess / "SUMMARY.md").exists())


if __name__ == "__main__":
    unittest.main()
