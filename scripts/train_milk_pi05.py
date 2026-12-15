"""Offline-only, single GPU experiments A, B and C. Strictly load the base and save trainable deltas."""
import argparse
import csv
import gc
import json
import math
from pathlib import Path
import random
import importlib.metadata
import shutil
import time

import numpy as np
import torch
from safetensors.torch import load_file, save_file
from lerobot.policies.pi05.modeling_pi05 import PI05Policy
from pi05_data import (Adapter, H, VIEWS, ACTION, OBS_STATE, TOKEN_HASH,
                       OBS_LANGUAGE_ATTENTION_MASK, policy_config, read, sha, write)

BASE_SHA = "0eb11ca9587678c1d2ef8cf32807c29f8ce53a2bfdfc1aa4a4c96f16fca59b0f"


def log(event, **values):
    print(json.dumps(dict(time=time.time(),event=event,**values),allow_nan=False),flush=True)


def load_base(base):
    file = base / "model.safetensors"
    if sha(file) != BASE_SHA:
        raise ValueError("PI05 base SHA mismatch")
    cfg = policy_config("cuda")
    with torch.device("cuda"):
        policy = PI05Policy(cfg)
    state = policy._convert_openpi_state_dict(load_file(file,device="cpu"))
    ref = policy.state_dict()
    converted = {}
    changed = 0
    for key, value in state.items():
        dst = key.replace(".vision_tower.vision_model.",".vision_tower.")
        assert dst not in converted and dst in ref and ref[dst].shape == value.shape, (key,dst)
        changed += int(dst != key)
        converted[dst] = value
    assert changed == 437 and converted.keys() == ref.keys()
    policy.load_state_dict(converted, strict=True)
    # Include language, expert, vision and projections in the value check.
    for k in converted:
        assert torch.equal(ref[k].flatten()[:16].cpu(), converted[k].flatten()[:16]), k
    log("strict_load",keys=len(ref),vision_remapped=changed,base_sha=BASE_SHA)
    return policy


class Pool:
    def __init__(self,args):
        cache = args.cache
        self.audit = read(cache/"complete.json")
        assert self.audit["tokenizer"] == TOKEN_HASH
        assert self.audit["mapping"] == sha(Path(__file__).with_name("pi05_data.py"))
        assert self.audit["dataset"] == sha(args.data/"SHA256SUMS")
        assert self.audit["stats"] == sha(args.data/"meta/stats.json")
        assert self.audit["numeric"] == sha(cache/"numeric.pt")
        self.images = {v:np.memmap(cache/(v+".raw"),mode="r",dtype=np.float16,
                         shape=(self.audit["frames"],3,224,224)) for v in VIEWS}
        assert self.audit["episodes"]==180 and self.audit["frames"]==53382
        self.gen = torch.Generator().manual_seed(args.seed)
        self.image_rows = None
        self.stats_path = args.data/"meta/stats.json"
        if getattr(args, "subset", None):
            from milk_subset import bind
            bind(self, args)
            return
        data = torch.load(cache/"numeric.pt", weights_only=True, map_location="cpu")
        self.values = data["batch"]
        self.start,self.end = data["starts"],data["ends"]
        self.ep = data["episodes"]
        assert len(self.start)==180 and len(self.ep)==53382
        with (args.data/"audit/episodes.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        picked = [next(i for i,r in enumerate(rows) if r["color"]==c) for c in ("blue","red","yellow")]
        self.fixed = self.start[picked]+(self.end[picked]-self.start[picked])//2
        self.adapter = Adapter(read(args.data/"meta/stats.json"),args.tokenizer,policy_config("cuda"))

    def random(self,n):
        ep = torch.randint(len(self.start),(n,),generator=self.gen)
        offset = (torch.rand(n,generator=self.gen)*(self.end[ep]-self.start[ep])).long()
        return self.start[ep]+offset

    def get(self,idx,device="cuda"):
        end = self.end[self.ep[idx]]
        windows = idx[:,None] + torch.arange(H)
        batch = {k:v[idx] for k,v in self.values.items() if k!=ACTION}
        batch[ACTION] = self.values[ACTION][torch.minimum(windows,end[:,None]-1)]
        batch["action_is_pad"] = windows>=end[:,None]
        assert not batch["action_is_pad"][:,0].any()
        image_idx = idx.numpy() if self.image_rows is None else self.image_rows[idx.numpy()]
        batch.update({k:torch.from_numpy(v[image_idx]) for k,v in self.images.items()})
        assert batch[ACTION].shape==(len(idx),50,7)
        assert batch[OBS_STATE].shape==(len(idx),7)
        assert batch[OBS_LANGUAGE_ATTENTION_MASK].any(dim=1).all()
        return {k:v.to(device,non_blocking=True) for k,v in batch.items()}


def trainables(model):
    params = {k:p for k,p in model.named_parameters() if p.requires_grad}
    assert any("gemma_expert" in k for k in params)
    assert all(".paligemma." not in k for k in params)
    return params


def optimizer(params,lr):
    return torch.optim.AdamW(list(params.values()),lr=lr,betas=(.9,.95),eps=1e-8,weight_decay=.01,fused=True)


def step(model,pool,params,opt,ids,micro,lr):
    model.train()
    opt.zero_grad(set_to_none=True)
    opt.param_groups[0]["lr"]=lr
    loss_total=0.
    parts=np.zeros(7)
    for x in ids.split(micro):
        batch=pool.get(x)
        with torch.autocast("cuda",dtype=torch.bfloat16):
            loss,values=model(batch)
        if not torch.isfinite(loss):
            raise FloatingPointError("nonfinite loss")
        scale=len(x)/len(ids)
        (loss*scale).backward()
        loss_total+=float(loss.detach())*scale
        parts+=np.asarray(values["loss_per_dim"])*scale
    grad=torch.nn.utils.clip_grad_norm_(list(params.values()),1.,error_if_nonfinite=True)
    opt.step()
    torch.cuda.synchronize()
    return dict(loss=loss_total,dim=parts.tolist(),grad=float(grad),lr=lr)


@torch.inference_mode()
def predict(model,pool):
    model.eval()
    batch=pool.get(pool.fixed)
    batch.pop(ACTION)
    batch.pop("action_is_pad")
    noise=torch.randn((3,H,32),generator=torch.Generator().manual_seed(831)).cuda()
    with torch.autocast("cuda",dtype=torch.bfloat16):
        pred=model.predict_action_chunk(batch,noise=noise)
    assert pred.shape==(3,50,7) and torch.isfinite(pred).all()
    return pool.adapter.physical(pred)


def save_expert(folder,params):
    tmp=folder.with_suffix(".partial")
    save_file({k:p.detach().contiguous() for k,p in params.items()},tmp)
    tmp.replace(folder)
    return sha(folder)


def reload_expert(folder,params,expected):
    assert sha(folder)==expected
    data=load_file(folder,device="cpu")
    assert set(data)==set(params)
    with torch.no_grad():
        for key,p in params.items():
            p.copy_(data[key])


def probe(model,pool,params,args):
    """Training-path and serialization probe, never used to initialize C."""
    opt=optimizer(params,1e-5)
    test=[]
    initial=params["model.action_out_proj.weight"].detach().clone()
    for n in [1,2,4,8,16]:
        torch.cuda.reset_peak_memory_stats()
        times=[]
        try:
            for i in range(4):
                start=time.perf_counter()
                metrics=step(model,pool,params,opt,pool.random(n),n,1e-5)
                times.append(time.perf_counter()-start)
        except torch.cuda.OutOfMemoryError:
            opt.zero_grad(set_to_none=True)
            log("probe_oom",batch=n)
            break
        record=dict(batch=n,allocated_mib=torch.cuda.max_memory_allocated()//2**20,
                    reserved_mib=torch.cuda.max_memory_reserved()//2**20,seconds=float(np.median(times[1:])),
                    examples_s=n/float(np.median(times[1:])))
        log("probe",**record,**metrics)
        test.append(record)
        if record["allocated_mib"]>31000:break
    gc.collect()
    torch.cuda.empty_cache()
    assert test and not torch.equal(initial,params["model.action_out_proj.weight"])
    assert all(p.grad is None for p in model.parameters() if not p.requires_grad)
    eligible=[m for m in test if m["allocated_mib"]<38000 and m["reserved_mib"]<43000]
    best=max(eligible,key=lambda r:r["examples_s"])
    # Use three fixed, colour-balanced windows to check a learning signal with repeatable noise.
    torch.manual_seed(args.seed)
    fixed_rng=torch.cuda.get_rng_state()
    fixed_cpu=torch.get_rng_state()
    losses=[]
    for i in range(100):
        if i%10==0 or i==99:
            torch.cuda.set_rng_state(fixed_rng)
            torch.set_rng_state(fixed_cpu)
        metrics=step(model,pool,params,opt,pool.fixed,min(3,best["batch"]),1e-5)
        if i%10==0 or i==99:
            log("tiny_fit",iteration=i+1,**metrics)
            losses.append(metrics["loss"])
    if not min(losses[-3:])<losses[0]:
        raise RuntimeError("check tiny fit before training")
    y=predict(model,pool)
    path=args.out/"probe.safetensors"
    checksum=save_expert(path,params)
    with torch.no_grad():
        params["model.action_out_proj.weight"].zero_()
    reload_expert(path,params,checksum)
    restored=predict(model,pool)
    torch.testing.assert_close(y,restored,atol=1e-5,rtol=1e-5)
    np.save(args.out/"predictions.npy",restored.numpy())
    report=dict(base=BASE_SHA,cache=pool.audit,resources=test,chosen=best,losses=losses,
                restored_max_error=float((restored-y).abs().max()),expert=checksum)
    write(args.out/"probe.json",report)
    log("probe_pass",batch=best["batch"],pred_shape=list(restored.shape))


def fit(model,pool,params,args):
    report=read(args.probe)
    assert report["base"]==BASE_SHA and report["cache"]==pool.audit
    micro=report["chosen"]["batch"]
    assert args.batch%micro==0
    opt=optimizer(params,args.lr)
    assert 1 <= micro <= 4
    assert report["chosen"]["seconds"]*(args.batch/micro)*args.steps*1.4 < args.deadline-time.time() or args.resume
    plan=dict(group=pool.audit.get("group","C"),seed=args.seed,steps=args.steps,lr=args.lr,micro=micro,batch=args.batch,
              base=BASE_SHA,cache=pool.audit,script=sha(Path(__file__)),torch=str(torch.__version__),
              sample="uniform_episode_then_uniform_frame",amp="bf16",train_expert_only=True,
              versions={k:importlib.metadata.version(k) for k in ("lerobot","transformers","sentencepiece","torchvision")},
              inputs=[*VIEWS,OBS_STATE],output=ACTION,frame_hz=30,action_type="absolute_joints_rad_gripper_m",
              tokenizer="PaliGemma SentencePiece BOS no EOS right pad 200",horizon=H,
              deployable=False,checkpoint="trainable tensors only, requires verified PI05 base and adapter")
    start=1
    if args.resume:
        assert read(args.out/"plan.json")==plan
        meta=read(args.out/"latest.json")
        folder=args.out/meta["folder"]
        reload_expert(folder/"expert.safetensors",params,meta["expert"])
        assert sha(args.out/meta["optimizer_path"])==meta["optimizer_sha"]
        state=torch.load(args.out/meta["optimizer_path"],map_location="cpu",weights_only=True)
        opt.load_state_dict(state["optimizer"])
        torch.set_rng_state(state["cpu"])
        torch.cuda.set_rng_state(state["gpu"])
        pool.gen.set_state(state["sampler"])
        start=meta["step"]+1
        del state
        log("restored",step=meta["step"])
    else:
        write(args.out/"plan.json",plan)
        shutil.copyfile(pool.stats_path,args.out/"stats.json")
        if args.subset:
            shutil.copyfile(args.subset/"selection.json",args.out/"selection.json")
            if plan["group"] == "B":
                shutil.copyfile(args.subset/"quality.json",args.out/"quality.json")
    warm=max(1,args.steps//30)
    running=time.perf_counter()
    for i in range(start,args.steps+1):
        frac=max(0,(i-warm)/(args.steps-warm))
        lr=args.lr*(i/warm if i<=warm else .1+.9*(1+math.cos(math.pi*frac))/2)
        t=time.perf_counter()
        ids=pool.random(args.batch)
        metrics=step(model,pool,params,opt,ids,micro,lr)
        elapsed=time.perf_counter()-t
        avg=(time.perf_counter()-running)/(i-start+1)
        if i<=5 or i%10==0:
            status=dict(step=i,steps=args.steps,seconds=elapsed,average=avg,
                        peak_mib=torch.cuda.max_memory_allocated()//2**20,**metrics)
            write(args.out/"progress.json",status)
            log("update",**status)
        limit=time.time()+max(300,avg*5)>args.deadline
        if i==10 or i%1000==0 or i==args.steps or limit:
            folder=args.out/f"step_{i:06d}"
            folder.mkdir(exist_ok=True)
            pred=predict(model,pool)
            np.save(folder/"sample_predictions.npy",pred.numpy())
            expert=save_expert(folder/"expert.safetensors",params)
            previous=args.out/"latest.json"
            slot=1-read(previous)["slot"] if previous.exists() else 0
            resume_path=args.out/f"optimizer-{slot}.pt"
            tmp=resume_path.with_suffix(".partial")
            torch.save(dict(optimizer=opt.state_dict(),cpu=torch.get_rng_state(),
                            gpu=torch.cuda.get_rng_state(),sampler=pool.gen.get_state()),tmp)
            tmp.replace(resume_path)
            mark=dict(step=i,folder=folder.name,expert=expert,optimizer_sha=sha(resume_path),
                      slot=slot,optimizer_path=resume_path.name)
            write(folder/"checksums.json",mark)
            write(args.out/"latest.json",mark)
            log("checkpoint",**mark)
            if i==10 and args.pause_at_ten:
                log("restart_check",step=i)
                return
            if limit and i<args.steps:
                log("time_budget_stop",step=i)
                return
    write(args.out/"finished.json",dict(step=args.steps,ended=time.time()))
    log("finished",steps=args.steps)


def main():
    parser=argparse.ArgumentParser()
    for name in ("cache","data","base","tokenizer","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--mode",choices=["probe","train"],required=True)
    parser.add_argument("--probe",type=Path)
    parser.add_argument("--subset",type=Path)
    parser.add_argument("--resume",action="store_true")
    parser.add_argument("--pause-at-ten",action="store_true")
    parser.add_argument("--seed",type=int,default=20261215)
    parser.add_argument("--lr",type=float,default=2.5e-5)
    parser.add_argument("--steps",type=int,default=6000)
    parser.add_argument("--batch",type=int,default=16)
    parser.add_argument("--deadline",type=float,required=True)
    args=parser.parse_args()
    assert args.deadline>time.time()+300 and torch.cuda.is_bf16_supported()
    assert not args.resume or args.mode=="train"
    assert args.steps>=10 and args.batch>0 and args.lr>0
    args.out.mkdir(parents=True,exist_ok=args.resume)
    torch.set_num_threads(3)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    log("start",mode=args.mode,torch=str(torch.__version__),gpu=torch.cuda.get_device_name())
    pool=Pool(args)
    model=load_base(args.base)
    params=trainables(model)
    write(args.out/"parameters.json",{k:p.numel() for k,p in params.items()})
    log("ready",trainable=sum(p.numel() for p in params.values()),total=sum(p.numel() for p in model.parameters()))
    if args.mode=="probe":
        probe(model,pool,params,args)
    else:
        fit(model,pool,params,args)


if __name__=="__main__":
    main()
