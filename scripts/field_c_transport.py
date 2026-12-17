"""Measure lossless transport of model inputs using saved observations only. No CAN."""
import argparse
import contextlib
import json
from pathlib import Path
import zlib
import subprocess
import sys
import time
import uuid

import numpy as np

if __package__:
    from . import check_c_rpc as rpc
else:
    import check_c_rpc as rpc

FORMAT = "rgb8-bilinear-neighbors-480x640-to-168x224-zlib-v2"
PIN = dict(rpc.PIN, transport=FORMAT)
SIZE = 336*448*3


def indices(n):
    # align_corners=False. Only these pixels contribute to bilinear interpolation.
    lo = np.floor((np.arange(n)+0.5)*20/7-0.5).astype(int)
    return np.column_stack((lo,lo+1)).ravel()


Y, X = indices(168)[:, None], indices(224)


def pack(pair):
    rpc.require(pair.shape==(480,1280,3) and pair.dtype==np.uint8,"pair")
    result = []
    for image in np.hsplit(pair,2):
        pixels = image[Y,X]
        pixels[:,1:] -= pixels[:,:-1]
        result.append(zlib.compress(pixels,1))
    return result


def unpack(data):
    reader = zlib.decompressobj()
    payload = reader.decompress(data,SIZE+1)
    rpc.require(len(payload)==SIZE and reader.eof and not reader.unused_data,"frame")
    values = np.frombuffer(payload,np.uint8).reshape(336,448,3)
    frame = np.zeros(rpc.RGB,np.uint8)
    frame[Y,X] = np.cumsum(values,axis=1,dtype=np.uint8)
    return frame


def read_pair(stream,row):
    pair = []
    for view in rpc.VIEWS:
        size = row[view]["wire_bytes"]
        rpc.require(type(size) is int and 0<size<=SIZE+1024, "wire length")
        payload = stream.read(size)
        rpc.require(len(payload)==size and rpc.digest(payload)==row[view]["wire_sha256"],"transport")
        pair.append(payload)
    return pair


def bench(folder, output, command):
    from PIL import Image
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    run = uuid.uuid4().hex
    rows = []
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        ready = rpc.receive(proc.stdout)
        rpc.require(ready["ready"] == PIN, "wrong transport")
        for seq in range(10):
            original = json.loads((folder/f"request_{seq}.json").read_text())
            reference = json.loads((folder/f"response_{seq}.json").read_text())
            expected = rpc.verify_response(original,reference,time.monotonic()+1)
            obs = original["observations"]
            pair = np.asarray(Image.open(folder/f"pair_{obs[0]['frame']}.png"))
            for view, image in zip(rpc.VIEWS, np.hsplit(pair,2)):
                rpc.require(all(row[view]["sha256"]==rpc.digest(image.tobytes()) for row in obs), "frame")
            start = time.monotonic()
            payloads = pack(pair)
            for row in obs:
                for view, payload in zip(rpc.VIEWS,payloads):
                    row[view]["wire_sha256"] = rpc.digest(payload)
                    row[view]["wire_bytes"] = len(payload)
            req = dict(run=run, seq=seq, pin=PIN, observations=obs)
            proc.stdin.write(rpc.encode(req))
            for _ in obs:
                for part in payloads:
                    proc.stdin.write(part)
            proc.stdin.flush()
            response = rpc.receive(proc.stdout)
            rpc.require(response["pin"]==PIN,"pin")
            actions = rpc.verify_response(req,response,start+30,pin=PIN)
            elapsed = (time.monotonic()-start)*1000
            row = dict(seq=seq, elapsed_ms=elapsed, server_ms=response["server_ms"],
                       max_abs=float(np.max(np.abs(actions-expected))))
            rows.append(row)
            print(row, flush=True)
            (output/f"response_{seq}.json").write_bytes(rpc.encode(response))
            (output/f"request_{seq}.json").write_bytes(rpc.encode(req))
        proc.stdin.close()
        rpc.require(proc.wait(timeout=20)==0, "exit")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdout.close()
        proc.stdin.close()
    (output/"timings.json").write_bytes(rpc.encode(rows))
    rpc.require(max(r["max_abs"] for r in rows)<=1e-5, "not equivalent")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["serve","bench"])
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.mode=="serve":
        with contextlib.redirect_stdout(sys.stderr):
            rpc.serve(args.source, args.target, wire=sys.modules[__name__])
    else:
        bench(args.source,args.target,args.command)
