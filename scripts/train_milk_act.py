"""Offline ACT baseline with explicit color conditioning. No controller imports."""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import pyarrow.parquet as pq
import torch
from safetensors.torch import load_model, save_model
from lerobot.configs import FeatureType, PolicyFeature
from lerobot.policies.act.configuration_act import ACTConfig
from lerobot.policies.act.modeling_act import ACTPolicy

STATE = "observation.state"
VIEWS = ["observation.images.fixed", "observation.images.wrist"]
COLORS = ["blue", "red", "yellow"]
TASKS = [f"Pick up the {c} milk carton and place it in the tray." for c in COLORS]
BACKBONE = "f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec"
RELEASE = "2c2c82a38fbe56c4932aae5663166847cf57a7589721c80703beb894d6f8eb20"
H = 50


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write(file, data):
    tmp = file.with_suffix(".partial")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")
    tmp.replace(file)


def policy(device):
    cfg = ACTConfig(
        input_features={STATE:PolicyFeature(FeatureType.STATE,(10,)),
                        **{v:PolicyFeature(FeatureType.VISUAL,(3,224,224)) for v in VIEWS}},
        output_features={"action":PolicyFeature(FeatureType.ACTION,(7,))},
        chunk_size=H, n_action_steps=H, optimizer_lr=1e-4, optimizer_lr_backbone=1e-5,
        device=device, push_to_hub=False)
    return ACTPolicy(cfg).to(device)


class Data:
    def __init__(self, root, cache, device):
        self.device = device
        audit = json.loads((cache/"complete.json").read_text())
        assert digest(root/"SHA256SUMS") == audit["dataset"] == RELEASE
        for line in (root/"SHA256SUMS").read_text().splitlines():
            h, file = line.split("  ",1)
            assert digest(root/file)==h, file
        assert digest(root/"meta/stats.json")==audit["stats"]
        stats = json.loads((root/"meta/stats.json").read_text())
        self.norm = {k: [torch.tensor(stats[k][n]) for n in ("mean","std")] for k in (STATE,"action")}
        table = pq.read_table(root/"data")
        meta = pq.read_table(root/"meta/episodes")
        manifest = [json.loads(line) for line in (root/"audit/manifest.jsonl").read_text().splitlines()]
        assert len(table)==53382 and len(manifest)==len(meta)==180 and len({r["parent_id"] for r in manifest})==180
        self.start,self.end = (torch.tensor(meta[k].to_pylist()) for k in ("dataset_from_index","dataset_to_index"))
        self.ep = torch.tensor(table["episode_index"].to_pylist())
        assert torch.equal(self.ep,torch.repeat_interleave(torch.arange(180),self.end-self.start))
        assert torch.equal(torch.tensor(table["frame_index"].to_pylist()),torch.arange(len(table))-self.start[self.ep])
        self.color = torch.tensor([TASKS.index(r["instruction"]) for r in manifest])
        assert torch.bincount(self.color).tolist()==[60,60,60]
        tasks = {r["task_index"]:TASKS.index(r["task"]) for r in pq.read_table(root/"meta/tasks.parquet").to_pylist()}
        assert torch.equal(torch.tensor([tasks[i] for i in table["task_index"].to_pylist()]),self.color[self.ep])
        self.state, self.action = [torch.tensor(table[k].to_pylist(),dtype=torch.float32) for k in (STATE,"action")]
        for k,x in ((STATE,self.state),("action",self.action)):
            m,s = self.norm[k]
            assert x.shape==(53382,7) and (s>0).all() and torch.isfinite(x).all()
            torch.testing.assert_close((x-m)/s*s+m,x,atol=1e-6,rtol=0)
        self.images={v:np.memmap(cache/(v+".raw"),mode="r",dtype=np.float16,shape=(len(table),3,224,224)) for v in VIEWS}
        self.rgb=[torch.tensor(x).reshape(1,3,1,1) for x in ([.485,.456,.406],[.229,.224,.225])]
        self.gen=torch.Generator().manual_seed(20261215)
        self.fixed=torch.stack([self.start[torch.where(self.color==i)[0][0]] for i in range(3)])

    def sample(self,n):
        ep=torch.randint(180,(n,),generator=self.gen)
        return self.start[ep]+(torch.rand(n,generator=self.gen)*(self.end[ep]-self.start[ep])).long()

    def get(self, idx, prompts=None):
        classes=self.color[self.ep[idx]] if prompts is None else torch.tensor([TASKS.index(p) for p in prompts])
        mean,std=self.norm[STATE]
        state=torch.cat([(self.state[idx]-mean)/std,torch.eye(3)[classes]],dim=1)
        batch={STATE:state}
        for k,v in self.images.items():
            batch[k]=(torch.from_numpy(v[idx.numpy()]).float()-self.rgb[0])/self.rgb[1]
        if prompts is None:
            future=idx[:,None]+torch.arange(H)
            end=self.end[self.ep[idx]][:,None]
            m,s=self.norm["action"]
            batch["action"]=(self.action[torch.minimum(future,end-1)]-m)/s
            batch["action_is_pad"]=future>=end
        return {k:v.to(self.device) for k,v in batch.items()}

    @torch.no_grad()
    def compare(self,model):
        batch=self.get(self.fixed[0].repeat(3),TASKS)
        assert torch.equal(batch[STATE][:,7:].cpu(),torch.eye(3))
        assert all(torch.equal(batch[k][0],batch[k][i]) for k in VIEWS for i in (1,2))
        t=time.monotonic()
        x=model.predict_action_chunk(batch).cpu()
        latency=time.monotonic()-t
        m,s=self.norm["action"]
        y=x*s+m
        assert y.shape==(3,H,7) and torch.isfinite(y).all()
        delta=[float((y[i,:,:6]-y[j,:,:6]).abs().max()) for i,j in ((0,1),(0,2),(1,2))]
        assert min(delta)>0
        return y,delta,latency


def run(args):
    device="cpu" if args.mode=="probe" else "cuda"
    torch.set_num_threads(2)
    torch.manual_seed(20261215)
    if device=="cuda":
        assert args.deadline and args.deadline-time.time()>300 and torch.cuda.is_available()
    weight=Path(torch.hub.get_dir())/"checkpoints/resnet18-f37072fd.pth"
    assert digest(weight)==BACKBONE
    data=Data(args.data,args.cache,device)
    steps,batch=(10,3) if device=="cpu" else (6000,16)
    args.out.mkdir(parents=True,exist_ok=False)
    model=policy(device)
    model.config.save_pretrained(args.out)
    opt=torch.optim.AdamW(model.get_optim_params(),lr=model.config.optimizer_lr,
                          weight_decay=model.config.optimizer_weight_decay)
    plan=dict(group="D",mode=args.mode,release=RELEASE,backbone=BACKBONE,script=digest(Path(__file__)),
              steps=steps,batch=batch,seed=20261215,horizon=H,colors=COLORS,tasks=TASKS,device=device,
              channels="standardized 6 joint rad + gripper m, then unscaled one-hot",views=VIEWS,
              stats=digest(args.data/"meta/stats.json"),parameters=sum(p.numel() for p in model.parameters()),
              normalization={k:[x.tolist() for x in vals] for k,vals in data.norm.items()},
              imagenet=[x.flatten().tolist() for x in data.rgb],allow_motion=False)
    write(args.out/"plan.json",plan)
    print("ready",plan["parameters"],flush=True)
    t0=time.monotonic()
    for i in range(1,steps+1):
        model.train()
        idx=data.sample(batch)
        if device=="cpu" and i==1:
            idx=data.fixed
        if device=="cpu" and i==2:
            idx=data.end[data.ep[data.fixed]]-1
        inputs=data.get(idx)
        if i==2 and device=="cpu":
            assert inputs["action_is_pad"].sum().item()==147
        opt.zero_grad(set_to_none=True)
        loss,detail=model(inputs)
        assert torch.isfinite(loss)
        loss.backward()
        grad=torch.nn.utils.clip_grad_norm_(model.parameters(),1.0,error_if_nonfinite=True)
        opt.step()
        if i<=10 or i%20==0:
            metrics=dict(step=i,loss=float(loss.detach()),grad=float(grad),**detail,
                         elapsed=time.monotonic()-t0,peak_mib=torch.cuda.max_memory_allocated()//2**20 if device=="cuda" else 0)
            print(json.dumps(metrics,allow_nan=False),flush=True)
            write(args.out/"progress.json",metrics)
        if i==steps or i%1000==0:
            path=args.out/f"step_{i:06d}.safetensors"
            before,delta,latency=data.compare(model)
            save_model(model,str(path))
            restored=policy(device)
            load_model(restored,str(path),strict=True)
            after,_,_=data.compare(restored)
            torch.testing.assert_close(before,after,atol=1e-6,rtol=1e-5)
            del restored
            np.save(path.with_suffix(".npy"),after.numpy())
            result=dict(step=i,sha256=digest(path),max_reload_error=float((before-after).abs().max()),
                        max_pair_joint_delta_rad=delta,batch3_seconds=latency,elapsed_seconds=time.monotonic()-t0)
            write(path.with_suffix(".json"),result)
            print("checkpoint",result,flush=True)
        if args.deadline and time.time()+60>args.deadline:
            raise TimeoutError("allocation ending")
    write(args.out/"finished.json",result)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("data","cache","out"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--mode",choices=("probe","train"),required=True)
    p.add_argument("--deadline",type=int)
    run(p.parse_args())
