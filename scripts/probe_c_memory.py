"""Measure offline C checkpoint loading and batch-one inference. Use the locked training environment."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import torch

MiB = 1024**2


def measured():
    torch.cuda.synchronize()
    proc = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory",
                           "--format=csv,noheader,nounits"], capture_output=True, text=True)
    values = [v.split(",") for v in proc.stdout.splitlines()]
    own = [int(m) for pid,m in values if pid.strip()==str(os.getpid()) and m.strip().isdigit()]
    return dict(allocated_peak_mib=torch.cuda.max_memory_allocated() // MiB,
                reserved_peak_mib=torch.cuda.max_memory_reserved() // MiB,
                sampled_process_mib=max(own, default=None))


def main(a):
    source = a.source.resolve()
    sys.path.insert(0, str(source))
    from train_milk_pi05 import Pool, load_base, trainables, reload_expert, sha, read, ACTION, H
    plan = read(a.run/"plan.json")
    mark = read(a.run/"latest.json")
    assert plan["group"] == "C" and mark["step"] == read(a.run/"finished.json")["step"] == 6000
    assert plan["script"] == sha(source/"train_milk_pi05.py")
    assert mark["expert"] == "fc2c98c864e139482ebd759e7685fe52b66043e35755d4eda0089cff3614336c"
    a.seed = plan["seed"]
    pool = Pool(a)
    assert plan["cache"] == pool.audit
    free, total = torch.cuda.mem_get_info()
    if free < 22000*MiB:
        raise SystemExit("Insufficient free VRAM for isolated test")
    torch.cuda.set_per_process_memory_fraction(min(1.0, 21*1024*MiB/total))
    torch.cuda.reset_peak_memory_stats()
    model = load_base(a.base)
    reload_expert(a.run/mark["folder"]/"expert.safetensors",trainables(model),mark["expert"])
    model.eval()
    report = dict(gpu=torch.cuda.get_device_name(), expert=mark["expert"],batch=1,
                  autocast="bf16",free_before_mib=free//MiB,loading=measured(),
                  param_bytes=sum(p.nelement()*p.element_size() for p in model.parameters()))
    torch.cuda.reset_peak_memory_stats()
    samples=[]
    generator=torch.Generator().manual_seed(831)
    with torch.inference_mode():
        for i,idx in enumerate(torch.cat([pool.fixed,pool.random(9)])):
            batch=pool.get(idx.reshape(1))
            batch.pop(ACTION)
            batch.pop("action_is_pad")
            noise=torch.randn((1,H,32),generator=generator).cuda()
            torch.cuda.synchronize()
            now=time.monotonic()
            with torch.autocast("cuda",dtype=torch.bfloat16):
                pred=model.predict_action_chunk(batch,noise=noise)
            out=pool.adapter.physical(pred)
            torch.cuda.synchronize()
            assert out.shape==(1,50,7) and torch.isfinite(out).all()
            samples.append(round((time.monotonic()-now)*1000,1))
            if i==0:
                report["first"]=measured()
    report.update(inference=measured(), windows=len(samples), model_ms=samples)
    print(json.dumps(report,allow_nan=False))
    a.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("data","cache","tokenizer","base","source","run","out"):
        p.add_argument("--"+name,required=True,type=Path)
    main(p.parse_args())
