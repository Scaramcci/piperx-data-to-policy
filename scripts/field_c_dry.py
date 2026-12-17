"""Read-only PiperX field check. Reuse the C replay protocol and the collection cameras."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import json
import socket
import struct
import subprocess
import sys
import time
import uuid

import numpy as np
from PIL import Image

if __package__:
    from . import check_c_rpc as rpc
else:
    import check_c_rpc as rpc


def decode(frames):
    joints = [n for key in (0x2A5, 0x2A6, 0x2A7) for n in struct.unpack(">ii", frames[key])]
    grip = frames[0x2A8]
    if grip[7] == 1:
        raise ValueError("Expected gripper width feedback, received angle")
    width = struct.unpack_from(">i", grip)[0] * 1e-6
    return np.asarray([*np.deg2rad(np.array(joints) / 1000), width], np.float32).tolist()


def feedback(channel):
    needed = {0x2A1, 0x2A5, 0x2A6, 0x2A7, 0x2A8}
    frames, times = {}, {}
    with socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW) as bus:
        bus.bind((channel,))
        end = time.monotonic()+1.5
        while frames.keys() != needed:
            bus.settimeout(max(0, end-time.monotonic()))
            key, size, data = struct.unpack("=IB3x8s", bus.recv(16))
            if key in needed and size == 8:
                frames[key], times[key] = data, time.time_ns()
    return decode(frames), {hex(k): [times[k], v.hex()] for k, v in frames.items()}


def capture(cams, channel, seq):
    # Drain the most recent buffered frames before taking a fresh pair.
    for _ in range(3):
        pair = [cam.get() for cam in cams]
    state, packets = feedback(channel)
    obs = dict(episode=0, frame=seq, state=state, state_ns=max(p[0] for p in packets.values()),
               feedback_frames=packets, source="field_readonly")
    raw = []
    for view, (rgb, _, stamp), cam in zip(rpc.VIEWS, pair, cams, strict=True):
        rpc.require(rgb.shape == rpc.RGB and rgb.dtype == np.uint8, "RGB")
        raw.append(rgb.tobytes())
        obs[view] = dict(sha256=rpc.digest(raw[-1]), serial=cam.serial, receive_ns=stamp, index=seq)
    return obs, b"".join(raw)


def selected_tasks(color):
    # Match the frozen three-sample warm-up and subsequent nine single requests.
    order = dict(zip(("r", "y", "b"), (rpc.TASKS[1], rpc.TASKS[2], rpc.TASKS[0])))
    return list(order.values()) if color == "all" else [order[color]] * 3


def saved_pair(directory):
    request = json.loads((directory/"request_1.json").read_bytes())
    rpc.require(request["pin"] == rpc.PIN, "saved model mismatch")
    obs = request["observations"][0].copy()
    obs.pop("task")
    obs["source"] = "saved_field_replay"
    with Image.open(directory/"pair_1.png") as image:
        pair = np.asarray(image)
    rpc.require(pair.shape == (480,1280,3) and pair.dtype == np.uint8, "saved RGB")
    parts = [part.tobytes() for part in np.hsplit(pair, 2)]
    for key, data in zip(rpc.VIEWS, parts):
        rpc.require(rpc.digest(data) == obs[key]["sha256"], "saved view mismatch")
    return obs, b"".join(parts)


def run(args):
    saved = saved_pair(args.replay) if args.replay else None
    if saved is None:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"Teleop_Data_Collection/example/teleop"))
        from piper_master_slave_collect import D455Camera
    out = args.out
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    run_id = uuid.uuid4().hex
    tasks = selected_tasks(args.color)
    print("只读推理，机械臂不会运动。输出目录", out.resolve())
    for task in dict.fromkeys(tasks):
        print(task)
    print("正在连接服务器并加载 C 组第 6000 步权重……", flush=True)
    start = time.monotonic()
    with ExitStack() as stack:
        proc = subprocess.Popen(args.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        def close():
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()
        stack.callback(close)
        ready = rpc.receive(proc.stdout)
        rpc.require(ready.get("ready") == rpc.PIN, "unexpected model")
        startup = time.monotonic()-start
        print("ready", ready["gpu"], startup, flush=True)
        cams = []
        for sn in (() if saved else (args.fixed, args.wrist)):
            cam = D455Camera(sn, 640, 480, 30)
            stack.callback(cam.stop)
            cams.append(cam)

        timings, predictions = [], []
        for seq in range(10):
            fresh = saved is None and (args.color != "all" or seq not in (2, 3))
            if saved is not None:
                obs, raw = saved
            elif fresh:
                obs, raw = capture(cams, args.channel, seq)
            prompts = tasks if not seq else [tasks[(seq-1) % 3]]
            req = dict(run=run_id, seq=seq, pin=rpc.PIN, observations=[dict(obs, task=t) for t in prompts])
            header = rpc.encode(req)
            oldest = min(obs[k]["receive_ns"] for k in rpc.VIEWS)
            before = time.monotonic()
            proc.stdin.write(header)
            for _ in prompts:
                proc.stdin.write(raw)
            proc.stdin.flush()
            resp = rpc.receive(proc.stdout)
            actions = rpc.verify_response(req, resp, before+30)
            elapsed = (time.monotonic()-before)*1000
            age = None if saved else (time.time_ns()-oldest)/1e6
            if fresh or (saved and seq == 1):
                image = np.frombuffer(raw, np.uint8).reshape((2, *rpc.RGB))
                Image.fromarray(np.hstack(image)).save(out/f"pair_{seq}.png")
            (out/f"request_{seq}.json").write_bytes(header)
            (out/f"response_{seq}.json").write_bytes(rpc.encode(resp))
            timings.append(dict(seq=seq, fresh=fresh, rtt_ms=elapsed, server_ms=resp["server_ms"],
                                oldest_receive_to_result_ms=age, pair_skew_ms=abs(
                                    obs[rpc.VIEWS[0]]["receive_ns"]-obs[rpc.VIEWS[1]]["receive_ns"])/1e6))
            if seq:
                predictions.append(actions[0])
            delta = np.rad2deg(actions[0, 0, :6]-obs["state"][:6])
            print(seq, prompts[0].split()[3], round(elapsed), "ms first delta deg", delta.round(2),
                  "width mm", round(actions[0,0,6]*1000,2), flush=True)
        proc.stdin.close()
        rpc.require(proc.wait(timeout=25) == 0, "server exit")
    diff = [float(np.max(np.abs(predictions[i][:,:6]-predictions[j][:,:6]))) for i,j in [(0,1),(0,2),(1,2)]] if args.color == "all" else None
    report = dict(run=run_id, startup_s=startup, ready=ready, timings=timings, tasks=list(dict.fromkeys(tasks)),
                  input_source=obs["source"],
                  same_image_max_joint_diffs_rad=diff, can_sends=0, allow_motion=False)
    (out/"report.json").write_bytes(rpc.encode(report))
    if diff is not None:
        print("同一画面换色，最大关节预测差（弧度）", diff)
    print("完成。已保存预热和 9 次单条预测，未发送动作。", out.resolve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--color", choices=("r","y","b","all"), default="all")
    parser.add_argument("--replay", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("channel")
    parser.add_argument("fixed")
    parser.add_argument("wrist")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    run(parser.parse_args())
