"""Freeze the A and B experiments. Only selected episodes contribute to numeric statistics and tokens."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from audit_pi05_release import digest, require, stratify
from build_milk_pi05 import stats

KEYS = ("observation.state", "action")
SEED = 20261215
V1 = "2c2c82a38fbe56c4932aae5663166847cf57a7589721c80703beb894d6f8eb20"


def select(root, quality=None):
    require(digest(root/"SHA256SUMS") == V1, "wrong release")
    for line in (root/"SHA256SUMS").read_text().splitlines():
        expected, file = line.split("  ", 1)
        if not file.startswith("videos/"):
            require(digest(root/file) == expected, file)
    manifest = [json.loads(line) for line in (root/"audit/manifest.jsonl").read_text().splitlines()]
    chosen = stratify(manifest, SEED)
    group = "A"
    if quality is not None:
        rule = json.loads(quality.read_text())
        require(rule["dataset"] == V1 and rule["group"] == "B" and rule["seed"] == SEED, "wrong ranking")
        chosen = rule["selected"]
        require(len(chosen)==90 and chosen==sorted(set(chosen)), "invalid quality subset")
        group = "B"
    table = pq.read_table(root/"data")
    episode = np.asarray(table["episode_index"])
    source = np.flatnonzero(np.isin(episode, chosen))
    parent = episode[source]
    ids, counts = np.unique(parent, return_counts=True)
    require(ids.tolist() == chosen and np.array_equal(parent, np.repeat(ids, counts)), "episode order")
    ends = np.cumsum(counts)
    starts = ends - counts
    require(np.array_equal(np.asarray(table["frame_index"])[source],
                           np.arange(len(source)) - np.repeat(starts, counts)), "frame order")
    rows = []
    for i, size in zip(chosen, counts, strict=True):
        m = manifest[i]
        require(m["episode_index"] == i and m["split"] == "train" and m["training_use"] == "supervision"
                and m["quality_status"] == "accepted_for_offline_pilot"
                and m["source_frames"][1] - m["source_frames"][0] == size, "eligibility")
        rows.append(dict(episode=i, parent=m["parent_id"], color=m["target_color"], layout=m["observed_layout"],
                         frames=int(size), task=m["instruction"], session=m["group_id"]))
    cells = Counter((r["color"], r["layout"]) for r in rows)
    require(len(cells) == 18 and set(cells.values()) == {5}, "unbalanced subset")
    # Match the release builder's float64 stats from Parquet lists, even for float32 storage.
    values = {k:np.asarray(table[k].to_pylist()) for k in KEYS}
    prior = json.loads((root/"meta/stats.json").read_text())
    for k in KEYS:
        for name, val in stats(values[k]).items():
            np.testing.assert_allclose(val, prior[k][name], atol=1e-12, rtol=0)
    subset = {k:v[source] for k,v in values.items()}
    desc = dict(group=group, seed=SEED, dataset=V1, episodes=rows, frames=len(source),
                sessions=dict(Counter(r["session"] for r in rows)))
    if quality is not None:
        desc["quality"] = digest(quality)
    return desc, {k:stats(v) for k,v in subset.items()}, subset, source, starts, ends


def bind(pool, args):
    import torch
    from pi05_data import Adapter, OBS_STATE, ACTION, policy_config, read
    path = args.subset
    selection = read(path/"selection.json")
    quality = path/"quality.json" if selection["group"]=="B" else None
    desc, statistics, values, frames, starts, ends = select(args.data,quality)
    require(desc == read(path/"selection.json") and args.seed == SEED, "selection drift")
    pool.stats_path = path/"stats.json"
    frozen = read(pool.stats_path)
    for k in KEYS:
        for key, value in statistics[k].items():
            np.testing.assert_allclose(frozen[k][key], value, atol=1e-12, rtol=0)
    pool.adapter = Adapter(frozen, args.tokenizer, policy_config("cpu"))
    rows = desc["episodes"]
    pool.start, pool.end = torch.tensor(starts), torch.tensor(ends)
    pool.ep = torch.repeat_interleave(torch.arange(len(rows)), pool.end - pool.start)
    tasks = [r["task"] for r in rows for _ in range(r["frames"])]
    pool.values, _ = pool.adapter.encode(torch.tensor(values[OBS_STATE], dtype=torch.float32), tasks,
                                         torch.tensor(values[ACTION], dtype=torch.float32))
    pool.image_rows = frames
    picked = [next(i for i,r in enumerate(rows) if r["color"] == c) for c in ("blue","red","yellow")]
    pool.fixed = pool.start[picked] + (pool.end[picked] - pool.start[picked]) // 2
    pool.audit = dict(dataset=V1, group=desc["group"], episodes=len(rows), frames=len(frames),
                      stats=digest(pool.stats_path), selection=digest(path/"selection.json"),
                      subset_code=digest(Path(__file__)), mapping=pool.audit["mapping"],
                      tokenizer=pool.audit["tokenizer"], image_source_frames=pool.audit["frames"])
    require(len(tasks)==len(frames) and len(frames)==len(pool.ep), "bad frame map")
    require(np.all(np.diff(frames)>0) and frames[-1]<pool.audit["image_source_frames"], "image indices")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("audit", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    prior = json.loads(args.audit.read_text())
    desc, statistics, *_ = select(args.data)
    require(prior["seed"] == SEED and prior["release_sha256"] == V1 and prior["raw_tx_checked"]
            and [r["episode"] for r in desc["episodes"]] == prior["A_candidate"], "previous audit mismatch")
    args.out.mkdir(parents=True, exist_ok=False)
    for name,value in (("stats", statistics), ("selection", desc)):
        (args.out/(name+".json")).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
    print(desc["frames"],desc["sessions"],digest(args.out/"selection.json"),digest(args.out/"stats.json"))
