"""Generate a blind review queue for quality calibration. Never use these partitions as policy validation."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
from random import Random


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def parent(row):
    return row["session"] + "/" + row["source_episode"]


def split(episodes, excluded, seed):
    if len(set(map(parent, episodes + excluded))) != len(episodes) + len(excluded):
        raise ValueError("duplicate parent")
    cells = defaultdict(list)
    for row in episodes:
        cells[row["color"],row["layout"]].append(row)
    if len(cells) != 18 or any(len(cell) != 10 for cell in cells.values()):
        raise ValueError("invalid v1 strata")
    rng = Random(seed)
    roles = ("calibration", "audit")
    chosen = {}
    # Systematic sampling after sorting by session, with a uniform random start per cell.
    for key in sorted(cells):
        group = sorted(cells[key], key=parent)
        start = rng.randrange(10)
        for k, role in enumerate(roles):
            r = group[(start + k*5) % 10]
            chosen[parent(r)] = (role, "random")
    for group, source in (([r for r in episodes if r["review_note"]], "review_note"),
                          ([r for r in excluded if r["reason"] != "同布局超出配额"], "excluded_case")):
        extra = sorted([parent(r) for r in group if parent(r) not in chosen])
        rng.shuffle(extra)
        start = rng.randrange(2)
        for i, key in enumerate(extra):
            chosen[key] = (roles[(start+i)%2], source)
    review = []
    for r in episodes + excluded:
        if parent(r) in chosen:
            role, source = chosen[parent(r)]
            flagged = bool(r["review_note"]) or source == "excluded_case"
            review.append(dict(parent=parent(r), role=role, source=source, color=r["color"], layout=r["layout"],
                               selection_probability=1.0 if flagged else 0.2, flagged=flagged,
                               v1_index=r.get("episode_index"), prior_note=r["review_note"]))
    rng.shuffle(review)
    for i, r in enumerate(review):
        r["blind_id"] = f"R{i+1:03d}"
    return review


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    root = args.release/"audit"
    version = hashlib.sha256((args.release/"SHA256SUMS").read_bytes()).hexdigest()
    files = {f:s for s,f in (line.split("  ",1) for line in (args.release/"SHA256SUMS").read_text().splitlines())}
    for name in ("episodes.csv","excluded.csv"):
        if hashlib.sha256((root/name).read_bytes()).hexdigest() != files["audit/"+name]:
            raise ValueError(name)
    seed = 20261216
    review = split(rows(root/"episodes.csv"),rows(root/"excluded.csv"),seed)
    args.out.mkdir(parents=True,exist_ok=False)
    (args.out/"key.json").write_text(json.dumps(dict(seed=seed,release=version,rows=review),
                                                ensure_ascii=False,indent=2)+"\n")
    with (args.out/"blind.csv").open("w",encoding="utf-8-sig",newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["blind_id","picked_color","outcome","regrasp","neighbor_disturbed",
                         "close_frame","lift_frame","release_frame","notes"])
        for r in review:
            writer.writerow([r["blind_id"]] + [""]*8)
    print(len(review),Counter((r["source"],r["role"]) for r in review),
          Counter(r["parent"].split("/")[0] for r in review))
