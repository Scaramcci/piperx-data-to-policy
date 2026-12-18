"""Serve C/6000 predictions to Teleop_Data_Collection's real deployment loop."""
import argparse
from types import SimpleNamespace
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import uuid

import numpy as np

from . import check_c_rpc as rpc
from .field_c_dry import selected_tasks
from .pi05_interval import run_slot
from .pi05_record import RunRecorder

ROOT = Path(__file__).resolve().parents[1]
TELEOP = ROOT.parent / "Teleop_Data_Collection"
STATS = ROOT / "checkpoints/field_C_20261217/checkpoints/C_20261215/stats.json"


def server_command(*, allow_custom_task=False):
    # Run the exact local protocol implementation in memory. Leave the archived
    # ten-request server and the training snapshots unchanged on disk.
    settings = (ROOT/"configs/.env.pi05").read_text()
    remote = dict(item.split("=", 1) for item in shlex.split(settings, comments=True))
    source = shlex.quote(Path(rpc.__file__).read_text())
    extra = " --allow-custom-task" if allow_custom_task else ""
    command = f"""
set -e
P={shlex.quote(remote["PI05_PROJECT"])}
S={shlex.quote(remote["PI05_SHARED"])}
cd "$P"
source "$S/activate.sh" piper-lerobot
export CUDA_VISIBLE_DEVICES=0 OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
source "$P/.envs/lerobot-cu128-t28/bin/activate"
exec timeout 510 python -Bu -c {source} serve "$P" "$S/openpi-cache/big_vision/paligemma_tokenizer.model" --continuous{extra}
"""
    return ["ssh", "-F", "/dev/null", "-T", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=10",
            "-o", "ServerAliveCountMax=2", "-p", remote["PI05_PORT"], remote["PI05_REMOTE"], command]


@contextmanager
def server(*, allow_custom_task=False):
    proc = subprocess.Popen(server_command(allow_custom_task=allow_custom_task), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        ready = rpc.receive(proc.stdout)
        rpc.require(ready.get("ready") == rpc.PIN, "incorrect C/6000 version")
        print("C/6000 ready", ready["gpu"], flush=True)
        yield proc, ready
        proc.stdin.close()
        rpc.require(proc.wait(timeout=25) == 0, "inference process failed")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdout.close()
        proc.stdin.close()


class RemotePi05:
    """Implement the observation and prediction interface consumed by hardware_run."""

    action_mode = "joint-absolute"
    n_obs_steps = 1
    n_action_steps = rpc.SCHEMA["shape"][0]
    image_shapes = {"cam_third": (3, 480, 640), "cam_wrist": (3, 480, 640)}
    device = SimpleNamespace(type="cuda", location="remote")

    def __init__(self, proc, ready, folder, task, recorder):
        self.proc = proc
        self.folder = folder
        self.task = task
        self.recorder = recorder
        self.seq = 0
        self.policy = SimpleNamespace(num_inference_steps=ready["num_inference_steps"])
        stats = json.loads(STATS.read_bytes())
        for key, name in [("action", "action"), ("observation.state", "state")]:
            for side in ("min", "max"):
                setattr(self, f"{name}_{side}", rpc.numeric(stats[key][side], (7,)))

    def predict(self, history):
        start = time.monotonic()
        current = history[-1]
        obs = dict(frame=self.seq, task=self.task, state=current["agent_pos"].tolist())
        # Teleop returns RGB CHW floats in [0, 1]. Restore original RGB bytes
        # so only the training processor performs resizing and normalization.
        images = []
        for view, key in zip(rpc.VIEWS, ("cam_third", "cam_wrist"), strict=True):
            rgb = np.rint(current[key].transpose(1, 2, 0) * 255).astype(np.uint8)
            data = rgb.tobytes()
            obs[view] = dict(sha256=rpc.digest(data))
            images.append(data)
        req = dict(run=self.folder.name, seq=self.seq, pin=rpc.PIN, observations=[obs])
        header = rpc.encode(req)
        self.proc.stdin.write(header)
        for data in images:
            self.proc.stdin.write(data)
        self.proc.stdin.flush()
        self.recorder.observation(self.seq, images)
        reply = rpc.receive(self.proc.stdout)
        actions = rpc.verify_response(req, reply, start + 30)[0]
        elapsed = time.monotonic() - start
        (self.folder / f"request_{self.seq}.json").write_bytes(header)
        (self.folder / f"response_{self.seq}.json").write_bytes(rpc.encode(reply))
        self.seq += 1
        return actions, elapsed


def resolve_config(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("mode", choices=("test", "r", "b", "y", "custom"))
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("--task", type=str, default=None,
                        help="Custom English language prompt (overrides mode default).")
    parser.add_argument("--out-dir", type=Path, default=None,
                        help="Optional parent directory for run artifacts.")
    parser.add_argument("--trial-id", type=str, default=None,
                        help="Optional trial identifier (e.g. ID-01, OOD-L1) used in folder name & metadata.")
    parser.add_argument("--max-inference-seconds", type=float, default=5.0)
    parser.add_argument("--max-seconds", type=float)
    parser.add_argument("--action-steps", type=int, default=10)
    parser.add_argument("--dry-run-config", action="store_true",
                        help="Offline config validation only; never imports hardware drivers or touches CAN.")
    parser.add_argument("channel")
    parser.add_argument("fixed")
    parser.add_argument("wrist")
    args = parser.parse_args(argv)
    test = args.mode == "test"
    if args.mode == "custom" and args.task is None:
        parser.error("mode 'custom' requires --task")
    if args.trial_id is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", args.trial_id):
        parser.error("--trial-id must match [A-Za-z0-9_-]{1,64}")
    if args.task is not None:
        task = args.task.strip()
        rpc.validate_task(task, allow_custom_task=True)
        custom_task = True
    else:
        task = selected_tasks("r" if test else args.mode)[0]
        custom_task = False
    allow_custom_task = task not in rpc.TASKS
    duration = args.max_seconds if args.max_seconds is not None else (1 if test else 30)
    base_dir = args.out_dir if args.out_dir is not None else (ROOT / "outputs" / ("P6-03" if test else "P6-04"))
    prefix = args.trial_id if args.trial_id else args.mode
    folder = base_dir / f"{prefix}_{uuid.uuid4().hex}"
    return dict(
        args=args, test=test, task=task, custom_task=custom_task,
        allow_custom_task=allow_custom_task, duration=duration, folder=folder,
    )


def main(argv=None):
    cfg = resolve_config(argv)
    args = cfg["args"]
    test = cfg["test"]
    task = cfg["task"]
    duration = cfg["duration"]
    folder = cfg["folder"]
    if args.dry_run_config:
        preview = dict(
            mode=args.mode, trial_id=args.trial_id, task=task,
            custom_task=cfg["custom_task"], allow_custom_task=cfg["allow_custom_task"],
            action_steps=args.action_steps, max_seconds=duration,
            max_inference_seconds=args.max_inference_seconds,
            channel=args.channel, fixed=args.fixed, wrist=args.wrist,
            folder=str(folder), can_sends=0,
        )
        print(json.dumps(preview, ensure_ascii=False, indent=2))
        return 0

    sys.path.insert(0, str(TELEOP))
    from example.deploy import piper_dp_real as dp
    from pyAgxArm import ArmModel

    os.umask(0o077)
    opts = dp.parse_args([
        "--execute", "--action-mode", "joint-absolute",
        "--can", args.channel, "--firmware", "v189",
        "--third-camera-serial", args.fixed, "--wrist-camera-serial", args.wrist,
        "--action-steps", str(args.action_steps), "--max-seconds", str(duration),
        "--max-inference-seconds", str(args.max_inference_seconds),
        "--checkpoint", str(STATS.parent / "step_006000/expert.safetensors"),
        "--log-dir", str(folder),
    ])
    with run_slot(ROOT / "outputs"):
        folder.mkdir(parents=True)
        meta = dict(
            mode=args.mode, trial_id=args.trial_id, task=task,
            custom_task=cfg["custom_task"], allow_custom_task=cfg["allow_custom_task"],
            action_steps=opts.action_steps, max_seconds=duration,
            max_inference_seconds=args.max_inference_seconds,
            channel=args.channel, fixed_serial=args.fixed, wrist_serial=args.wrist,
            pin=rpc.PIN, started_at_utc=datetime.now(timezone.utc).isoformat(),
        )
        (folder / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
        print(task, "连续测试，不动夹爪" if test else "连续抓放", opts.can)
        print(f"{opts.rate:g} Hz，每轮 {opts.action_steps} 步，时间预算 {duration:g} 秒。输出目录 {folder}")
        print("原程序会在 RUN 提示前使能从臂。请先清空工作区并确认独立急停可用。")
        print("RUN 后自动录制 fixed.mp4 和 wrist.mp4，逐轮推理原图保存在 pair_*.png。")
        with RunRecorder(folder, task, opts.action_steps) as recorder, server(allow_custom_task=cfg["allow_custom_task"]) as (proc, ready):
            model = RemotePi05(proc, ready, folder, task, recorder)
            return dp.hardware_run(opts, model, robot=ArmModel.PIPER_X, command_gripper=not test,
                                   recorder=recorder)


if __name__ == "__main__":
    raise SystemExit(main())
