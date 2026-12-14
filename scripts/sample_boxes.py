"""Stratified whole-episode sampling from an independently reviewed training manifest."""
import argparse
from itertools import product
import json
from pathlib import Path
from random import Random


def select_episodes(rows, per_group, seed):
    if per_group < 1:
        raise ValueError("每组至少选一条")
    groups = {key: [] for key in product(("yellow", "red", "blue"), range(1, 7))}
    seen = set()
    for row in rows:
        if not (row.get("quality_status") == "accepted" and row.get("training_use") == "supervision"
                and row.get("split_role") == "train_demo" and row.get("outcome") == "success"
                and row.get("synthetic") is False):
            continue
        key = row["session_id"], row["episode_id"]
        if key in seen:
            raise ValueError(f"重复示教 {key}")
        seen.add(key)
        group = (row["color"], int(row["layout_id"].removeprefix("L")))
        if group not in groups or row["layout_id"] != f"L{group[1]:02}":
            raise ValueError(f"颜色或布局无效 {key}")
        groups[group].append(row)
    missing = [f"{c} L{i:02} 缺 {per_group-len(g)}" for (c, i), g in groups.items() if len(g) < per_group]
    if missing:
        raise ValueError("合格训练示教不足，" + "，".join(missing))
    rng = Random(seed)
    sample = []
    for group in groups.values():
        group.sort(key=lambda row: (row["session_id"], row["episode_id"]))
        rng.shuffle(group)
        sample.extend(group[:per_group])
    rng.shuffle(sample)
    return sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--per-group", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    with args.reviewed.open(encoding="utf8") as f:
        try:
            chosen = select_episodes((json.loads(line) for line in f if line.strip()), args.per_group, args.seed)
        except (KeyError, ValueError) as exc:
            parser.error(str(exc))
    with args.output.open("x", encoding="utf8") as f:
        for row in chosen:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"共 {len(chosen)} 条，随机种子 {args.seed}，清单 {args.output}")


if __name__ == "__main__":
    main()
