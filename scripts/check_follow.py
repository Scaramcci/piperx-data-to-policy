"""Replay two received CAN logs offline. No USB access or motion output."""
import argparse
import csv
import heapq
import json
import struct
import sys
from math import radians, degrees
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.piper_follow import RelativeFollow, encode_target

LEADER = (0x155, 0x156, 0x157, 0x159)
FOLLOWER = (0x2A5, 0x2A6, 0x2A7, 0x2A8)
GAP_NS = 200_000_000  # Historical replay threshold only.


def packets(path, ids):
    previous = -1
    with path.open() as stream:
        for row in csv.DictReader(stream):
            stamp = int(row["host_ns"])
            if stamp <= previous:
                raise ValueError(f"nonmonotonic timestamp: {path}")
            previous = stamp
            code = int(row["can_id"], 16)
            if code in ids:
                yield stamp, code, struct.unpack(">ii", bytes.fromhex(row["payload_hex"]))


def replay(folder):
    paths = ("leader.csv", "follower.csv") if (folder / "leader.csv").exists() else ("usb_1.csv", "usb_3.csv")
    streams = [packets(folder / path, ids) for path, ids in zip(paths, (LEADER, FOLLOWER))]
    last = {}
    values = {}
    pending = set()
    follow = RelativeFollow(GAP_NS, (1,) * 7)
    stopped = None
    count = 0
    spans = []
    grips = []
    feedback = []
    continuous_since = None
    for stamp, code, pair in heapq.merge(*streams):
        if follow.origin and not stopped:
            expired = [key for key in LEADER + FOLLOWER if stamp - last[key] > GAP_NS]
            if expired:
                stopped = {"stale": hex(expired[0]), "at_ns": last[expired[0]] + GAP_NS}
        if not follow.origin and code in last and stamp - last[code] > GAP_NS:
            continuous_since = None
            pending.clear()
        last[code] = stamp
        values[code] = pair
        if code == LEADER[-1]:
            grips.append(pair[0])
        if code == FOLLOWER[-1]:
            feedback.append(pair[0])
        if code in LEADER:
            pending.add(code)
        if stopped or len(pending) != 4 or len(last) != 8:
            continue
        if stamp - min(last.values()) > GAP_NS:
            pending.clear()
            continue
        pending.clear()
        if continuous_since is None:
            continuous_since = stamp
        if stamp - continuous_since < GAP_NS:
            continue
        leader = tuple(radians(v / 1000) for key in LEADER[:3] for v in values[key]) + (grips[-1] / 1e6,)
        measured = tuple(radians(v / 1000) for key in FOLLOWER[:3] for v in values[key]) + (feedback[-1] / 1e6,)
        target = follow.update(stamp, leader, measured)
        frames = encode_target(target, None)
        if len(frames) != 3 or (count == 0 and target != measured):
            raise ValueError("invalid preview")
        spans.append(max(abs(degrees(x-y)) for x, y in zip(target[:6], follow.origin[1][:6])))
        count += 1
    def bounds(samples):
        return [min(samples) / 1000, max(samples) / 1000] if samples else None
    return {"preview_groups": count, "first_gap": stopped, "leader_grip_mm": bounds(grips),
            "follower_grip_mm": bounds(feedback), "max_preview_delta_deg": round(max(spans, default=0), 3),
            "gripper_command": None, "hardware_sends": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    result = replay(parser.parse_args().folder)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["preview_groups"] else 1)
