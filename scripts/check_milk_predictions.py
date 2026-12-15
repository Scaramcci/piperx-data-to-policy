"""Compare C's three fixed training windows with the saved predictions. No hardware I/O."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import pyarrow.parquet as pq


def read(path):
    return json.loads(path.read_text())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def reference(data, run):
    plan = read(run / "plan.json")
    if (plan["group"], plan["horizon"], plan["action_type"]) != ("C", 50, "absolute_joints_rad_gripper_m"):
        raise ValueError("Only the C run with 50 absolute actions is supported")
    if digest(data / "SHA256SUMS") != plan["cache"]["dataset"] or digest(run / "stats.json") != plan["cache"]["stats"]:
        raise ValueError("Run and release do not match")
    files = {file: sha for sha, file in (line.split("  ", 1) for line in (data / "SHA256SUMS").read_text().splitlines())}
    for file in [data / "audit/episodes.csv", *(data / "data").rglob("*.parquet")]:
        if digest(file) != files[file.relative_to(data).as_posix()]:
            raise ValueError(f"Release checksum mismatch for {file.name}")
    with (data / "audit/episodes.csv").open(encoding="utf-8-sig") as stream:
        episodes = list(csv.DictReader(stream))
    table = pq.read_table(data / "data", columns=["episode_index", "frame_index", "action"])
    ep = np.asarray(table["episode_index"])
    frames = np.asarray(table["frame_index"])
    targets, windows = [], []
    for color in ("blue", "red", "yellow"):
        i = next(k for k, row in enumerate(episodes) if row["color"] == color)
        ids = np.flatnonzero(ep == i)
        start = len(ids) // 2
        if (int(episodes[i]["episode_index"]) != i or len(ids) != int(episodes[i]["length"])
                or not np.all(np.diff(ids) == 1) or not np.array_equal(frames[ids], np.arange(len(ids))) or len(ids) - start < 50):
            raise ValueError("Unexpected episode boundaries")
        targets.append(table["action"].slice(int(ids[start]), 50).to_pylist())
        windows.append(dict(color=color, episode=i, start_frame=start))
    return windows, np.asarray(targets), read(run / "stats.json")["action"]


def metrics(pred, target, stats):
    if pred.shape != target.shape or pred.shape != (3, 50, 7) or not np.isfinite(pred).all():
        raise ValueError("Expected three finite 50-step, 7-dimensional predictions")
    low, high = np.asarray(stats["min"]), np.asarray(stats["max"])
    outside = (pred < low) | (pred > high)
    return dict(outside_demo_range=outside.sum(axis=(0, 1)).tolist(),
                largest_excess=np.maximum(0, np.maximum(low - pred, pred - high)).max(axis=(0, 1)).tolist(),
                mae_per_window=np.abs(pred - target).mean(axis=1).tolist(),
                max_step_change=np.abs(np.diff(pred, axis=1)).max(axis=(0, 1)).tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--launcher-pid", type=int)
    parser.add_argument("--deadline", type=int)
    args = parser.parse_args()
    if (args.launcher_pid is None) != (args.deadline is None):
        parser.error("Pass both --launcher-pid and --deadline to follow a live run")
    windows, target, stats = reference(args.data, args.run)
    report = dict(windows=windows, units=["rad"] * 6 + ["m"], training_samples_only=True, checkpoints={})
    args.report.parent.mkdir(exist_ok=True, parents=True)
    while True:
        live = False
        if args.launcher_pid and time.time() < args.deadline:
            try:
                live = b"run_milk_c.sh" in Path(f"/proc/{args.launcher_pid}/cmdline").read_bytes()
            except FileNotFoundError:
                pass
        latest = read(args.run / "latest.json")["step"]
        for marker in sorted(args.run.glob("step_*/checksums.json")):
            meta = read(marker)
            step = meta["step"]
            if step > latest or step in report["checkpoints"]:
                continue
            if marker.parent.name != meta["folder"] or meta["folder"] != f"step_{step:06d}":
                raise ValueError("Inconsistent checkpoint identity")
            path = marker.parent / "sample_predictions.npy"
            result = metrics(np.load(path, allow_pickle=False), target, stats)
            report["checkpoints"][step] = dict(expert=meta["expert"], sample_sha256=digest(path), **result)
            temp = args.report.with_suffix(".tmp")
            temp.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
            temp.replace(args.report)
            print(step, result["outside_demo_range"], flush=True)
        finished = args.run / "finished.json"
        if not live or (finished.exists() and read(finished)["step"] in report["checkpoints"]):
            break
        time.sleep(60)


if __name__ == "__main__":
    main()
