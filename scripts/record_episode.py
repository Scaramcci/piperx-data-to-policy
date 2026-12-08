#!/usr/bin/env python3
"""Seal one synthetic episode using the same recording and stop contracts."""

import argparse
import json
import signal
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.fake_device import FAKE_LIMITS, FAKE_TARGET, FAKE_TIMING, FakeTransport, sample
from src.hardware_adapter import CAMERAS, MotionGate, Permit
from src.recorder import Recorder

FAKE_META = {
    "session_id": "fake_session", "episode_id": "fake_0001", "operator_id": "synthetic",
    "task_id": "synthetic", "instruction_id": "fake_instruction",
    "instruction_text": "synthetic capture fixture", "target_object_id": "fake_object",
    "target_id": "fake_target", "layout_id": "fake_layout", "split_role": "train_demo",
    "control_version": "fake-1", "schema_version": "piperx-raw-draft-1",
}
FRAME_COUNT = 4


def _make_assets(directory: Path):
    for role, color in zip(CAMERAS, ("red", "blue"), strict=True):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s=32x32:r=10",
                        "-frames:v", str(FRAME_COUNT), "-c:v", "mpeg4", str(directory / f"{role}.mp4")],
                       check=True, timeout=30)
    for name in ("before", "after"):
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(directory / "fixed.mp4"),
                        "-frames:v", "1", "-threads", "1", str(directory / f"{name}.jpg")],
                       check=True, timeout=30)


def _interrupted(signum, _frame):
    raise SystemExit(128 + signum)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="directory for synthetic evidence")
    parser.add_argument("--config", type=Path, help="optional JSON metadata overrides for the fake episode")
    parser.add_argument("--exercise-stop", action="store_true", help="allow sends only to FakeTransport")
    args = parser.parse_args(argv)
    try:
        extra = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
        if not isinstance(extra, dict) or extra.keys() - (FAKE_META.keys() | {"parent_episode_id"}):
            raise ValueError("config must be a JSON object with synthetic episode metadata only")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    meta = FAKE_META | extra | {"synthetic": True, "training_use": "analysis_only"}
    config = {"episode": meta, "hardware": "FakeTransport", "dry_run": not args.exercise_stop,
              "timing": asdict(FAKE_TIMING), "limits": asdict(FAKE_LIMITS) if args.exercise_stop else None}
    transport = FakeTransport()
    with tempfile.TemporaryDirectory(prefix="piperx-fake-") as directory:
        assets = Path(directory)
        _make_assets(assets)
        gate = MotionGate(transport, FAKE_TIMING, dry_run=config["dry_run"],
                          limits=FAKE_LIMITS if args.exercise_stop else None)
        try:
            with Recorder(args.output, meta, config, gate) as recorder:
                for asset in sorted(assets.iterdir()):
                    recorder.asset(asset.name, asset)
                sample(recorder, transport, 0)
                recorder.start()
                if args.exercise_stop:
                    recorder.arm(Permit(meta["session_id"], meta["episode_id"], gate.clock() + 1_000_000_000,
                                        "fake-supervisor", "fake-check"))
                for seq in range(1, FRAME_COUNT):
                    sample(recorder, transport, seq)
                    recorder.command(FAKE_TARGET)
        finally:
            gate.close("cli_exit")
    completion = json.loads((recorder.final_dir / "completion.json").read_text(encoding="utf-8"))
    print(json.dumps({"episode": str(recorder.final_dir), "sends": len(transport.sent_targets),
                      "stops": transport.stop_calls, "integrity": completion["integrity"]}, ensure_ascii=False))
    return int(completion["integrity"] != "complete" or completion["outcome"] == "aborted")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _interrupted)
    sys.exit(main())
