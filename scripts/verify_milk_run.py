"""Read-only checkpoint verification before releasing the GPU to another experiment."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time


def read(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_run(args):
    run, logs = args.run, args.logs
    plan = read(run/"plan.json")
    config = read(args.config)
    cache = plan["cache"]
    require(plan["group"] == args.group and plan["base"] == config["base_sha256"], "base/group")
    require(cache["dataset"] == config["release_manifest_sha256"] == sha(args.data/"SHA256SUMS"), "data")
    require(cache["stats"] == sha(run/"stats.json") and cache["tokenizer"] == sha(args.tokenizer)
            == config["tokenizer_sha256"], "stats/tokenizer")
    require(plan["script"] == sha(args.source/"train_milk_pi05.py")
            and cache["mapping"] == sha(args.source/"pi05_data.py"), "source mismatch")
    require(plan["seed"] == config["seed"] and plan["steps"] == config["pi05"]["steps"] == 6000
            and plan["batch"] == 16 and plan["micro"] == 4 and plan["lr"] == 2.5e-5
            and plan["horizon"] == 50 and plan["train_expert_only"], "budget mismatch")
    if args.group in ("A","B"):
        require(cache["selection"] == sha(run/"selection.json") == sha(args.subset/"selection.json")
                and cache["episodes"] == 90, "subset mismatch")
    latest = read(run/"latest.json")
    target = latest["step"] if args.preflight else plan["steps"]
    if not args.preflight:
        require(read(run/"finished.json")["step"] == read(run/"progress.json")["step"] ==
                latest["step"] == target, "incomplete run")
    updates = []
    for name in ("cold_start","resume"):
        for line in (logs/(name+".log")).read_text().splitlines():
            if '"event": "update"' not in line:
                continue
            d = json.loads(line)
            require(len(d["dim"]) == 7 and all(math.isfinite(x) for x in
                    [d["loss"],d["grad"],d["lr"],*d["dim"]]), "invalid metrics")
            if d["step"] % 10 == 0 and d["step"] <= target:
                updates.append(d)
    require([d["step"] for d in updates] == list(range(10,target+1,10)), "missing/duplicate updates")
    for step in (10, *range(1000,target+1,1000)):
        folder = run/f"step_{step:06d}"
        marker = read(folder/"checksums.json")
        require(marker["step"] == step and marker["folder"] == folder.name, "checkpoint identity")
        if step == target:
            require(marker == latest, "latest mismatch")
        if step in config["pi05"]["candidates"] or step == target:
            require(sha(folder/"expert.safetensors") == marker["expert"], "expert checksum")
    require(sha(run/latest["optimizer_path"]) == latest["optimizer_sha"], "optimizer checksum")
    print("verified", args.group, target, "updates", len(updates), flush=True)
    return plan, latest


def evaluate(args, plan, latest):
    import numpy as np
    import pyarrow.parquet as pq
    import torch

    # Reuse the exact training snapshot, including its feature names and denormalizer.
    sys.path.insert(0,str(args.source.resolve()))
    from train_milk_pi05 import Pool, load_base, trainables, reload_expert, predict
    from pi05_data import ACTION, OBS_STATE, write
    torch.set_num_threads(3)
    args.seed = plan["seed"]
    pool = Pool(args)
    require(pool.audit == plan["cache"], "input cache mismatch")
    model = load_base(args.base)
    folder = args.run/latest["folder"]
    reload_expert(folder/"expert.safetensors", trainables(model), latest["expert"])
    stored = np.load(folder/"sample_predictions.npy", allow_pickle=False)
    restored = predict(model, pool).numpy()
    require(stored.shape == restored.shape == (3,50,7) and np.isfinite(restored).all(), "prediction")
    np.testing.assert_allclose(restored, stored, atol=1e-5, rtol=1e-5)
    stats = read(args.run/"stats.json")[ACTION]
    outside = ((restored < stats["min"]) | (restored > stats["max"])).sum(axis=(0,1))
    # Compare language responses on identical observations and identical diffusion noise.
    table = pq.read_table(args.data/"data", columns=[OBS_STATE,ACTION])
    raw = torch.tensor(table[OBS_STATE].to_pylist())
    targets = np.asarray(table[ACTION].to_pylist())
    selected = np.arange(len(raw)) if args.group == "C" else pool.image_rows
    offsets = selected[pool.fixed.numpy()]
    require(torch.all(pool.end[pool.ep[pool.fixed]]-pool.fixed >= 50).item(), "short fixed window")
    ref = targets[offsets[:,None] + np.arange(50)]
    prompts = sorted(set(r["instruction"] for r in map(json.loads,
                    (args.data/"audit/manifest.jsonl").read_text().splitlines())))
    require(len(prompts) == 3, "missing prompts")
    differences, timings, responses = [], [], []
    with torch.inference_mode():
        noise = torch.randn((1,50,32), generator=torch.Generator().manual_seed(831)).repeat(3,1,1).cuda()
        for start in pool.start[pool.ep[pool.fixed]]:
            batch = pool.get(start.repeat(3))
            batch.pop(ACTION)
            batch.pop("action_is_pad")
            data,_ = pool.adapter.encode(raw[int(selected[start.item()])].repeat(3,1), prompts)
            batch.update({k:v.cuda() for k,v in data.items()})
            torch.cuda.synchronize()
            t = time.monotonic()
            with torch.autocast("cuda", dtype=torch.bfloat16):
                y = model.predict_action_chunk(batch, noise=noise)
            result = pool.adapter.physical(y).numpy()
            timings.append(time.monotonic()-t)
            require(result.shape == (3,50,7) and np.isfinite(result).all(), "invalid language probe")
            responses.append(result)
            differences.append([float(np.abs(result[i,:,:6]-result[j,:,:6]).max())
                                for i,j in [(0,1),(0,2),(1,2)]])
    np.savez(args.report.with_suffix(".npz"), predictions=restored, targets=ref, prompt_predictions=responses)
    report = dict(group=args.group, step=latest["step"], expert=latest["expert"], base=plan["base"],
                  cache=pool.audit, training_samples_only=True, allow_motion=False,
                  max_reload_error=float(abs(restored-stored).max()), outside_demo_range=outside.tolist(),
                  fixed_mae=np.abs(restored-ref).mean(axis=(0,1)).tolist(),
                  prompts=prompts, pair_max_joint_delta_rad=differences, batch3_seconds=timings,
                  passed=bool(not outside.any() and min(map(min,differences)) > 0))
    write(args.report, report)
    print(report)
    require(report["passed"], "review fixed sample range or identical language responses")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("run","logs","data","source","base","config","cache","tokenizer","report"):
        p.add_argument("--"+key, type=Path, required=True)
    p.add_argument("--group", required=True, choices=["C","A","B"])
    p.add_argument("--subset", type=Path)
    p.add_argument("--preflight", action="store_true", help="Only check the latest saved checkpoint on CPU")
    args = p.parse_args()
    plan, latest = check_run(args)
    if not args.preflight:
        evaluate(args, plan, latest)
