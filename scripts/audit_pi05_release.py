"""Read-only v1 audit. Report timing and movement metrics without inventing success labels."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from random import Random

import numpy as np
import pyarrow.parquet as pq


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(test, reason):
    if not test:
        raise ValueError(reason)


def stratify(rows, seed):
    cells = defaultdict(list)
    parents = set()
    for row in rows:
        require(row["parent_id"] not in parents, "duplicate parent")
        parents.add(row["parent_id"])
        cells[row["target_color"], row["observed_layout"]].append(row)
    require(len(cells) == 18 and all(len(c) == 10 for c in cells.values()), "coverage")
    rng = Random(seed)
    selected = []
    for k in sorted(cells):
        selected.extend(rng.sample(sorted(cells[k], key=lambda r:r["parent_id"]), 5))
    return sorted(r["episode_index"] for r in selected)


def decode_tx(table):
    seven = []
    for code in ("0x155", "0x156", "0x157", "0x159"):
        raw = np.frombuffer(b"".join(table[code].to_pylist()), dtype=">i4").reshape(-1, 2)
        seven.append(raw[:, :1] / 1e6 if code == "0x159" else np.deg2rad(raw / 1000))
    return np.concatenate(seven, axis=1)


def audit(root, out, seed, raw=None):
    audit_dir = root/"audit"
    integrity = (root/"SHA256SUMS").read_text().splitlines()
    for record in integrity:
        expected, name = record.split("  ", 1)
        p = (root/name).resolve()
        require(p.is_relative_to(root) and digest(p) == expected, f"checksum {name}")
    entries = list(map(json.loads, (audit_dir/"manifest.jsonl").read_text().splitlines()))
    data = pq.read_table(root/"data")
    episodes = pq.read_table(root/"meta/episodes")
    tx = pq.read_table(audit_dir/"tx_payload.parquet")
    frames = pq.read_table(audit_dir/"frame_map.parquet")
    require(len(episodes)==len(entries)==180 and len(data)==len(tx)==len(frames)==53382, "counts")
    for t in (data, frames, tx):
        require(np.array_equal(t["index"].to_numpy(),np.arange(len(data))), "index")
    action = np.array(data["action"].to_pylist())
    state = np.array(data["observation.state"].to_pylist())
    require(np.isfinite(action).all() and np.isfinite(state).all(), "nonfinite")
    require(action.shape == state.shape == (len(tx),7), "channel order")
    require(np.allclose(action,decode_tx(tx),rtol=0,atol=2e-7), "TX values or units")
    tasks = {row["task_index"]:row["task"] for row in pq.read_table(root/"meta/tasks.parquet").to_pylist()}
    require(len(tasks)==3,"task count")
    times = np.asarray(frames["state_ns"])
    fixed = np.asarray(frames["fixed_receive_ns"])
    wrist = np.asarray(frames["wrist_receive_ns"])
    require(np.all(np.maximum(fixed,wrist)<=times),"noncausal image")
    stamps = np.asarray(frames["tx_echo_ns"].to_pylist())
    forward = np.asarray(frames["first_future"])
    require(np.all(np.diff(stamps,axis=1)>=0),"packet ordering")
    require(np.all(stamps[forward,0]>times[forward]) and
            np.all(stamps[forward,-1]-times[forward]<=10**9//30) and
            np.all(stamps[~forward,-1]<=times[~forward]),"TX timing")
    selected = stratify(entries,seed)
    metrics = []
    signatures = set()
    pos = 0
    for i,e in enumerate(entries):
        a,b = (episodes[k][i].as_py() for k in ("dataset_from_index","dataset_to_index"))
        require(a==pos and b>a and e["episode_index"]==i, f"boundary {i}")
        require(e["control_source"]=="expert" and e["split"]=="train" and
                e["training_use"]=="supervision" and e["quality_status"]=="accepted_for_offline_pilot",f"source {i}")
        require(e["instruction"]==f"Pick up the {e['target_color']} milk carton and place it in the tray.",f"label {i}")
        require({tasks[j] for j in data["task_index"][a:b].to_pylist()}=={e["instruction"]},f"task {i}")
        for t in (data, frames):
            require(np.all(t["episode_index"][a:b].to_numpy()==i) and
                    np.array_equal(t["frame_index"][a:b].to_numpy(),np.arange(b-a)),f"episode indices {i}")
        require(np.array_equal(frames["source_frame"][a:b].to_numpy(),np.arange(*e["source_frames"])),f"cut {i}")
        require(all(np.all(np.diff(x[a:b])>0) for x in (fixed,wrist,times)),f"clock {i}")
        if raw:
            source = (raw/e["source_relative_to_milk_v1"]).resolve()
            require(source.is_relative_to(raw), "raw path")
            orig = int(e["parent_id"].rsplit("/",1)[1])
            log = source/"tx"/f"episode_{orig:06d}.jsonl"
            require(digest(log)==e["tx_sha256"],f"TX source {i}")
            packets = list(map(json.loads,log.read_text().splitlines()))
            source_lines = frames["tx_lines_1based"][a:b].to_pylist()
            for col,key in enumerate(("0x155","0x156","0x157","0x159")):
                for j,packet in enumerate(tx[key][a:b].to_pylist()):
                    line = source_lines[j][col]
                    require(1<=line<=len(packets),f"TX line {i}")
                    raw_packet=packets[line-1]
                    require(raw_packet["can_id"]==int(key,16) and bytes.fromhex(raw_packet["data_hex"])==packet
                            and raw_packet["timestamp_ns"]==stamps[a+j,col],f"TX payload {i}:{j}")
        signature=hashlib.sha256(action[a:b].tobytes()+state[a:b].tobytes()).hexdigest()
        require(signature not in signatures,f"exact duplicate {i}")
        signatures.add(signature)
        q=state[a:b,:6]
        dt=np.diff(times[a:b])*1e-9
        velocity=np.diff(q,axis=0)/dt[:,None]
        acceleration=np.diff(velocity,axis=0)/((dt[:-1]+dt[1:])*.5)[:,None]
        metrics.append(dict(episode_index=i,parent_id=e["parent_id"],color=e["target_color"],layout=e["observed_layout"],
                            session=e["group_id"],frames=b-a,in_A=i in selected,
                            max_camera_skew_ms=float(np.max(abs(fixed[a:b]-wrist[a:b]))/1e6),
                            hold_fraction=float(np.mean(~forward[a:b])),
                            max_hold_ms=float(max(0,np.max(times[a:b]-stamps[a:b,-1]))/1e6),
                            joint_travel_rad=float(np.linalg.norm(np.diff(q,axis=0),axis=1).sum()),
                            p95_accel_rad_s2=float(np.quantile(np.linalg.norm(acceleration,axis=1),.95)),
                            grip_travel_m=float(abs(np.diff(state[a:b,6])).sum())))
        pos=b
    require(pos==len(data),"uncovered frames")
    out.mkdir(parents=True,exist_ok=False)
    with (out/"episode_metrics.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(metrics[0]))
        w.writeheader()
        w.writerows(metrics)
    summary=dict(episodes=len(entries),frames=len(data),release_sha256=digest(root/"SHA256SUMS"),
                 hashes=len(integrity),raw_tx_checked=bool(raw),video_check="checksums only",
                 hardware_limits_checked=False,quality_ranking="pending calibration",seed=seed,
                 A_candidate=selected,A_counts=dict(Counter(entries[i]["target_color"] for i in selected)),
                 C_D=list(range(len(entries))), B_candidate=None)
    (out/"audit.json").write_text(json.dumps(summary,indent=2)+"\n")
    print("verified",len(entries),len(data),"A candidates",summary["A_counts"],"raw",bool(raw))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("data",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--raw",type=Path)
    p.add_argument("--seed",type=int,default=20261215)
    a=p.parse_args()
    audit(a.data.resolve(),a.out,a.seed,a.raw.resolve() if a.raw else None)
