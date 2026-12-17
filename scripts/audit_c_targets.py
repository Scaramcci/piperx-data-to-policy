"""Compare saved field predictions with the original joint-absolute deployment preprocessing."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import time

import numpy as np

if __package__:
    from . import check_c_rpc as rpc
else:
    import check_c_rpc as rpc

ROOT = Path(__file__).resolve().parents[1]


def preview(directory):
    sys.path.insert(0,str(ROOT.parent/"Teleop_Data_Collection/example/deploy"))
    import piper_dp_real as deploy
    original = sys.argv
    try:
        sys.argv = [deploy.__file__]
        args = deploy.parse_args()
    finally:
        sys.argv = original
    stats = ROOT/"checkpoints/field_C_20261217/checkpoints/C_20261215/stats.json"
    rpc.require(rpc.digest(stats.read_bytes())==rpc.PIN["stats"],"stats")
    limits = json.loads(stats.read_bytes())["action"]
    model = SimpleNamespace(action_min=np.array(limits["min"]), action_max=np.array(limits["max"]))
    results = []
    for seq in range(1,10):
        req = json.loads((directory/f"request_{seq}.json").read_bytes())
        resp = json.loads((directory/f"response_{seq}.json").read_bytes())
        pred = rpc.verify_response(req,resp,time.monotonic()+1)[0]
        obs = req["observations"][0]
        origin = np.array(obs["state"])
        prev = origin
        trace = []
        for i, raw in enumerate(pred):
            alpha = min(1., (i+1)/args.chunk_blend_steps) if args.chunk_blend_steps else 1.
            target = origin + alpha*(raw-origin)
            prev, details = deploy.sanitize_action(raw,prev,model,args,execution_target=target)
            trace.append(details)
        cmds = np.array([t["safe"] for t in trace])
        results.append(dict(seq=seq, task=obs["task"], first_deg=np.rad2deg(cmds[0,:6]-origin[:6]).tolist(),
                            first_width_mm=cmds[0,6]*1000, peak_width_mm=cmds[:,6].max()*1000,
                            negative_widths=int((pred[:,6]<0).sum()),
                            above_max=int((pred[:,6]>deploy.PIPER_GRIPPER_UPPER).sum()),
                            trace=trace))
    return dict(mode="offline_replay", can_sends=0, source_sha=rpc.digest(Path(deploy.__file__).read_bytes()),
                original_timeout_s=args.max_inference_seconds, original_gripper_m=[
                    deploy.PIPER_GRIPPER_LOWER, deploy.PIPER_GRIPPER_UPPER], results=results)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    folder = p.parse_args().directory
    report=preview(folder)
    (folder/"target_preview.json").write_bytes(rpc.encode(report))
    for row in report["results"]:
        print(row["seq"], np.round(row["first_deg"],3), row["first_width_mm"], row["peak_width_mm"],
              row["negative_widths"],row["above_max"])
