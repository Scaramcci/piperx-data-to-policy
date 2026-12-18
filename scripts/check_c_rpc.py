"""Replay C/6000 on a private SSH stdio channel. No live device or command interface."""
import argparse
import contextlib
import csv
import hashlib
import itertools
import json
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

import numpy as np

VIEWS = ("observation.images.fixed", "observation.images.wrist")
RGB = (480, 640, 3)
SIZE = int(np.prod(RGB))
SCHEMA = dict(views=VIEWS, rgb="uint8 HWC 480x640", units="J1:J6 rad, gripper m",
              action_space="physical_absolute", shape=[50, 7], mode="offline_replay_v1")
PIN = dict(schema=hashlib.sha256(json.dumps(SCHEMA).encode()).hexdigest(),
           base="0eb11ca9587678c1d2ef8cf32807c29f8ce53a2bfdfc1aa4a4c96f16fca59b0f",
           expert="fc2c98c864e139482ebd759e7685fe52b66043e35755d4eda0089cff3614336c",
           stats="aac1e85972daade8b62793b70ac3e2fdb67a0d675694717d2dd9e7f912f4b6e6",
           adapter="2d72d92aa5f277b2448535e9a77a69102ec6917c66ac83dcaa03f6964fd68310",
           trainer="240038da98c8416de4d4276541d5894c6e30ea6ec7f8ed61b28786e2028d52cc",
           tokenizer="8986bb4f423f07f8c7f70d0dbe3526fb2316056c17bae71b1ea975e77a168fc6")
TASKS = [f"Pick up the {c} milk carton and place it in the tray." for c in ("blue", "red", "yellow")]
LIMIT = 100_000


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate_task(task, *, allow_custom_task=False):
    if allow_custom_task:
        require(isinstance(task, str) and 1 <= len(task.strip()) <= 300
                and "\n" not in task and "\r" not in task, "prompt")
    else:
        require(task in TASKS, "prompt")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, allow_nan=False, separators=(",", ":")) + "\n").encode()


def receive(stream, *, allow_eof=False):
    def unique(items):
        result = dict(items)
        require(len(result) == len(items), "duplicate key")
        return result
    line = stream.readline(LIMIT + 1)
    if allow_eof and line == b"":
        return None
    require(line.endswith(b"\n") and len(line) <= LIMIT, "missing or oversized message")
    obj = json.loads(line, object_pairs_hook=unique)
    encode(obj)  # Reject nonfinite numbers, including exponent overflow.
    return obj


def numeric(values, shape):
    a = np.asarray(values)
    require(a.shape == shape and a.dtype.kind in "fiu" and np.isfinite(a).all(), "invalid array")
    return a


def verify_response(req, resp, deadline, *, pin=PIN):
    require(time.monotonic() <= deadline, "expired")
    require(resp.get("id") == digest(encode(req)) and resp.get("pin") == pin, "wrong request/model")
    require(resp.get("action_space") == "physical_absolute", "units")
    require(0 <= float(resp["server_ms"]) < 30000, "duration")
    n = len(req["observations"])
    numeric(resp["state_normalized"], (n, 7))
    numeric(resp["normalized"], (n, 50, 7))
    return numeric(resp["actions"], (n, 50, 7))


def serve(root, tokenizer, *, wire=None, requests=10, continuous=False, allow_custom_task=False):
    require(2 <= requests <= 1001, "request budget")
    pin = PIN if wire is None else wire.PIN
    import torch
    source = root/"outputs/P5-02/20261215"
    run = root/"checkpoints/C_20261215"
    base = root/"checkpoints/pi05_base-22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0"
    for name, path in [("adapter", source/"pi05_data.py"), ("trainer", source/"train_milk_pi05.py"),
                       ("stats", run/"stats.json"), ("tokenizer", tokenizer)]:
        require(digest(path.read_bytes()) == PIN[name], name)
    sys.path.insert(0, str(source))
    from train_milk_pi05 import load_base, reload_expert, trainables, BASE_SHA
    from pi05_data import Adapter, policy_config, read, resize_with_pad_torch, OBS_STATE
    require(__debug__ and BASE_SHA == PIN["base"] and torch.cuda.is_bf16_supported(), "environment")
    model = load_base(base)
    reload_expert(run/"step_006000/expert.safetensors", trainables(model), PIN["expert"])
    model.eval()
    adapter = Adapter(read(run/"stats.json"), tokenizer, policy_config("cuda"))

    @torch.inference_mode()
    def predict(obs, raw):
        batch, _ = adapter.encode(torch.tensor([row["state"] for row in obs], dtype=torch.float32),
                                  [row["task"] for row in obs])
        state = batch[OBS_STATE].tolist()
        for j, view in enumerate(VIEWS):
            images = np.stack([np.frombuffer(pair[j], np.uint8).reshape(RGB) if wire is None
                               else wire.unpack(pair[j]) for pair in raw])
            x = torch.from_numpy(images).float()/255
            batch[view] = resize_with_pad_torch(x, 224, 224).permute(0, 3, 1, 2).half().contiguous()
        batch = {k: v.cuda() for k, v in batch.items()}
        noise = torch.randn((len(obs), 50, 32), generator=torch.Generator().manual_seed(831)).cuda()
        with torch.autocast("cuda", dtype=torch.bfloat16):
            pred = model.predict_action_chunk(batch, noise=noise)
        actions = adapter.physical(pred)
        return dict(actions=actions.tolist(), normalized=pred.float().cpu().tolist(), state_normalized=state)

    def send(obj):
        sys.__stdout__.buffer.write(encode(obj))
        sys.__stdout__.buffer.flush()

    ready = dict(ready=pin, gpu=torch.cuda.get_device_name(), torch=torch.__version__)
    if continuous:
        # Warm up the actual single-observation shape before opening any hardware.
        warm = [dict(state=[0.0]*7, task=TASKS[0])]
        predict(warm, [[bytes(SIZE), bytes(SIZE)]])
        ready["num_inference_steps"] = model.config.num_inference_steps
    send(ready)
    stream = sys.stdin.buffer
    session = None
    sequences = itertools.count() if continuous else range(requests)
    for seq in sequences:
        signal.alarm(180 if (continuous and seq == 1) else 30)
        req = receive(stream, allow_eof=continuous)
        if req is None:
            break
        if session is None:
            session = req["run"]
        require(req["run"] == session and req["seq"] == seq and req["pin"] == pin, "session/order")
        obs = req["observations"]
        require(len(obs) == (3 if seq == 0 and not continuous else 1), "batch")
        raw = []
        for row in obs:
            validate_task(row["task"], allow_custom_task=allow_custom_task)
            numeric(row["state"], (7,))
            if wire is not None:
                raw.append(wire.read_pair(stream, row))
                continue
            pair = [stream.read(SIZE) for _ in VIEWS]
            for view, data in zip(VIEWS, pair):
                require(len(data) == SIZE and digest(data) == row[view]["sha256"], "RGB")
            raw.append(pair)
        start = time.monotonic()
        result = predict(obs, raw)
        send(dict(id=digest(encode(req)), pin=pin, action_space="physical_absolute",
                  server_ms=1000*(time.monotonic()-start), **result))
    signal.alarm(0)


def samples(root):
    import av
    import pyarrow.parquet as pq

    def frame_at(view, index):
        for path in sorted((root/"videos"/view).glob("*/*.mp4")):
            with av.open(str(path)) as video:
                stream = video.streams.video[0]
                if index >= stream.frames:
                    index -= stream.frames
                    continue
                pts = round(index / 30 / stream.time_base)
                video.seek(pts, stream=stream)
                for frame in video.decode(video=0):
                    if frame.pts == pts:
                        rgb = frame.to_ndarray(format="rgb24")
                        require(rgb.shape == RGB, "resolution")
                        return rgb.tobytes()
                break
        raise ValueError("video index")

    hashes = json.loads((root/"audit/rgb_sha256.json").read_text())
    meta = pq.read_table(root/"audit/frame_map.parquet")
    table = pq.read_table(root/"data")
    with (root/"audit/episodes.csv").open(encoding="utf-8-sig") as f:
        episodes = list(csv.DictReader(f))
    result = []
    for task, index in zip(TASKS, (136, 10854, 32289)):
        row = meta.slice(index, 1).to_pylist()[0]
        data = table.slice(index, 1).to_pylist()[0]
        require(all(row[k] == data[k] for k in ("episode_index", "frame_index", "index")), "index")
        require(episodes[row["episode_index"]]["task"] == task, "color")
        obs = dict(episode=row["episode_index"], frame=row["frame_index"], state_ns=row["state_ns"],
                   state=data["observation.state"], task=task)
        payload = []
        for view in VIEWS:
            rgb = frame_at(view, index)
            require(digest(rgb) == hashes[view][str(index)], "source RGB")
            obs[view] = dict(sha256=digest(rgb), index=index,
                             receive_ns=row[view.split(".")[-1]+"_receive_ns"])
            payload.append(rgb)
        result.append((obs, b"".join(payload)))
    return result


def client(out, command):
    root = Path(__file__).resolve().parents[1]
    cases = samples(root/"data/collection/milk_pi05_v1")
    bundle = root/"checkpoints/field_C_20261217"
    ref = bundle/"checkpoints/C_20261215/step_006000/sample_predictions.npy"
    require(digest(ref.read_bytes()) == "7e9e0d52dd03171f1080038c41fba8d0f84ba9da69ad83d1de360537b18704c5",
            "reference hash")
    expected = np.load(ref, allow_pickle=False)
    with np.load(bundle/"outputs/P5-03/20261215/verified_C.npz", allow_pickle=False) as audit:
        np.testing.assert_array_equal(expected, audit["predictions"])
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    run = uuid.uuid4().hex
    results, rtt, server = [], [], []
    start = time.monotonic()
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        signal.alarm(480)
        ready = receive(proc.stdout)
        require(ready.get("ready") == PIN, "server version")
        cold = time.monotonic()-start
        print(ready["gpu"], ready["torch"], "startup_s", cold, flush=True)
        with (out/"action_trace.jsonl").open("xb") as log:
            for seq in range(10):
                signal.alarm(31)
                batch = cases if seq == 0 else [cases[(seq-1) % 3]]
                req = dict(run=run, seq=seq, pin=PIN, observations=[c[0] for c in batch])
                header = encode(req)
                (out/f"request_{seq}.json").write_bytes(header)
                start = time.monotonic()
                proc.stdin.write(header)
                for _, raw in batch:
                    proc.stdin.write(raw)
                proc.stdin.flush()
                resp = receive(proc.stdout)
                (out/f"response_{seq}.json").write_bytes(encode(resp))
                actions = verify_response(req, resp, start+30)
                elapsed = (time.monotonic()-start)*1000
                print(seq, "round_trip_ms", round(elapsed, 1), "server_ms", round(resp["server_ms"], 1), flush=True)
                if seq:
                    results.append(actions[0])
                    rtt.append(elapsed)
                    server.append(resp["server_ms"])
                else:
                    err = float(np.abs(actions-expected).max())
                    np.testing.assert_allclose(actions, expected, atol=1e-5, rtol=1e-5)
                for (obs, _), chunk in zip(batch, actions):
                    for j, target in enumerate(chunk):
                        log.write(encode(dict(request_id=resp["id"], episode=obs["episode"], chunk_index=j,
                                              prediction=target.tolist(), planned_ns=None, limited=None,
                                              sent=False, feedback=None)))
        proc.stdin.close()
        require(proc.wait(timeout=25) == 0, "server exit")
    finally:
        signal.alarm(0)
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
        proc.stdin.close()
    repeat = np.asarray(results).reshape(3, 3, 50, 7)
    repeat_diff = float(np.abs(repeat-repeat[0]).max())
    require(repeat_diff <= 1e-5, "repeatability")
    report = dict(run=run, schema=SCHEMA, ready=ready, startup_s=cold, reference_max_abs=err,
                  repeated_single_max_abs=repeat_diff, single_rtt_ms=rtt, server_ms=server,
                  median_ms=float(np.median(rtt)), max_ms=max(rtt), can_sends=0, allow_motion=False)
    (out/"equivalence_report.json").write_bytes(encode(report))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("serve")
    s.add_argument("project", type=Path)
    s.add_argument("tokenizer", type=Path)
    s.add_argument("--requests", type=int, default=10)
    s.add_argument("--continuous", action="store_true")
    s.add_argument("--allow-custom-task", action="store_true")
    c = sub.add_parser("client")
    c.add_argument("out", type=Path)
    c.add_argument("command", nargs=argparse.REMAINDER)
    args = p.parse_args()

    def timeout(*_):
        raise TimeoutError("offline replay timeout")

    signal.signal(signal.SIGALRM, timeout)
    if args.mode == "serve":
        try:
            with contextlib.redirect_stdout(sys.stderr):
                serve(args.project, args.tokenizer, requests=args.requests, continuous=args.continuous,
                      allow_custom_task=args.allow_custom_task)
        except Exception as exc:
            sys.stdout.buffer.write(encode(dict(error=type(exc).__name__)))
            raise
    else:
        client(args.out, args.command)
