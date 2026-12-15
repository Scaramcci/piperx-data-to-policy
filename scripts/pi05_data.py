"""PiperX offline LeRobot v3 input adapter for the pinned PI05 policy. No hardware imports."""
import argparse
from collections import Counter
import concurrent.futures
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil

import av
import numpy as np
import pyarrow.parquet as pq
import sentencepiece
import torch
from lerobot.configs import FeatureType, PolicyFeature
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.lerobot_types import TransitionKey as Key
from lerobot.policies.common.vla_utils import resize_with_pad_torch
from lerobot.policies.pi05.configuration_pi05 import PI05Config
from lerobot.policies.pi05.processor_pi05 import Pi05PrepareStateTokenizerProcessorStep
from lerobot.processor import NormalizerProcessorStep, UnnormalizerProcessorStep
from lerobot.utils.constants import ACTION, OBS_LANGUAGE_ATTENTION_MASK, OBS_LANGUAGE_TOKENS, OBS_STATE

VIEWS = ("observation.images.fixed", "observation.images.wrist")
H = 50
TOKEN_HASH = "8986bb4f423f07f8c7f70d0dbe3526fb2316056c17bae71b1ea975e77a168fc6"


def sha(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    tmp.replace(path)


def policy_config(device):
    inputs = {OBS_STATE: PolicyFeature(FeatureType.STATE, (7,))}
    inputs.update({v: PolicyFeature(FeatureType.VISUAL, (3, 480, 640)) for v in VIEWS})
    cfg = PI05Config(input_features=inputs, output_features={ACTION: PolicyFeature(FeatureType.ACTION, (7,))},
                     device=device, dtype=torch.float32, push_to_hub=False, train_expert_only=True,
                     chunk_size=H, n_action_steps=H, use_relative_actions=False, empty_cameras=0)
    cfg.validate_features()
    assert list(cfg.image_features) == list(VIEWS)
    return cfg


class Adapter:
    """Use locked LeRobot quantiles and state prompt, then the public OpenPI PaliGemma .model."""

    def __init__(self, stats, tokenizer, cfg):
        assert sha(tokenizer) == TOKEN_HASH
        self.sp = sentencepiece.SentencePieceProcessor(model_file=str(tokenizer))
        assert (self.sp.vocab_size(), self.sp.bos_id(), self.sp.pad_id()) == (257152, 2, 0)
        self.length = cfg.tokenizer_max_length
        numeric = {k: {q: np.asarray(stats[k][q], dtype=np.float32) for q in ("q01","q99")}
                   for k in (OBS_STATE, ACTION)}
        for v in numeric.values():
            assert np.all(v["q99"] > v["q01"])
        features = cfg.input_features | cfg.output_features
        self.norm = NormalizerProcessorStep(features=features, norm_map=cfg.normalization_mapping, stats=numeric)
        self.denorm = UnnormalizerProcessorStep(features=features, norm_map=cfg.normalization_mapping, stats=numeric)
        self.prompt = Pi05PrepareStateTokenizerProcessorStep(max_state_dim=cfg.max_state_dim)

    def encode(self, state, tasks, action=None):
        tr = {Key.OBSERVATION: {OBS_STATE: state}, Key.COMPLEMENTARY_DATA: {"task": list(tasks)}}
        if action is not None:
            tr[Key.ACTION] = action
        normalized = self.norm(tr)
        text = self.prompt(normalized)[Key.COMPLEMENTARY_DATA]["task"]
        ids = self.sp.encode(text, add_bos=True, add_eos=False, num_threads=2)
        tokens = torch.zeros((len(ids), self.length), dtype=torch.long)
        for j, row in enumerate(ids):
            assert 1 < len(row) <= self.length and row[0] == 2 and 0 not in row
            tokens[j,:len(row)] = torch.tensor(row)
        result = {OBS_STATE: normalized[Key.OBSERVATION][OBS_STATE],
                  OBS_LANGUAGE_TOKENS: tokens, OBS_LANGUAGE_ATTENTION_MASK: tokens.ne(0)}
        if action is not None:
            result[ACTION] = normalized[Key.ACTION]
            restored = self.denorm(normalized)
            torch.testing.assert_close(restored[Key.ACTION], action, atol=1e-6, rtol=0)
            torch.testing.assert_close(restored[Key.OBSERVATION][OBS_STATE], state, atol=1e-6, rtol=0)
        return result, text

    def physical(self, pred):
        return self.denorm({Key.ACTION: pred.detach().float().cpu()})[Key.ACTION]


def prepare(root, cache, tokenizer):
    assert not (cache/"complete.json").exists()
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    for line in (root/"SHA256SUMS").read_text().splitlines():
        expected, file = line.split("  ", 1)
        assert sha(root/file) == expected
    info = read(root/"meta/info.json")
    n = info["total_frames"]
    assert (info["fps"], info["total_episodes"], n) == (30, 180, 53382)
    assert shutil.disk_usage(cache).free > 2*n*3*224*224*2+6*1024**3
    with (root/"audit/episodes.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    cells = Counter((r["color"], r["layout"]) for r in rows)
    assert len(cells) == 18 and set(cells.values()) == {10}
    table = pq.read_table(root/"data")
    meta = pq.read_table(root/"meta/episodes")
    assert len(table) == n and len(meta) == len(rows)
    tasks = [r["task"] for r in rows]
    ep = np.asarray(table["episode_index"])
    a = np.asarray(meta["dataset_from_index"])
    b = np.asarray(meta["dataset_to_index"])
    assert a[0] == 0 and b[-1] == n and np.array_equal(a[1:], b[:-1])
    assert np.array_equal(np.repeat(np.arange(180), b-a), ep)
    assert np.array_equal(np.asarray(table["frame_index"]), np.arange(n)-a[ep])
    state, action = [torch.tensor(table[k].to_pylist(), dtype=torch.float32) for k in (OBS_STATE,ACTION)]
    assert state.shape == action.shape == (n,7) and torch.isfinite(state).all() and torch.isfinite(action).all()
    adapter = Adapter(read(root/"meta/stats.json"), tokenizer, policy_config("cpu"))
    batch, prompts = adapter.encode(state, [tasks[i] for i in ep], action)
    example, text = adapter.encode(state[:1].repeat(3,1), sorted(set(tasks)))
    assert len(torch.unique(example[OBS_LANGUAGE_TOKENS], dim=0)) == 3
    print("PROMPTS", text, "MAX TOKENS", int(batch[OBS_LANGUAGE_ATTENTION_MASK].sum(1).max()),flush=True)
    torch.save(dict(batch=batch, starts=torch.tensor(a), ends=torch.tensor(b), episodes=torch.tensor(ep)),
               cache/"numeric.pt")
    hashes = read(root/"audit/rgb_sha256.json")
    def decode(view):
        tmp = cache/(view+".raw")
        images = np.memmap(tmp, dtype=np.float16, mode="w+", shape=(n,3,224,224))
        offset = checked = 0
        for shard in sorted((root/"videos"/view).glob("*/*.mp4")):
            with av.open(str(shard)) as video:
                v = video.streams.video[0]
                v.thread_count = 3
                buf = []
                for i, frame in enumerate(video.decode(video=0)):
                    assert abs(frame.time-i/30) < 1e-6
                    rgb = frame.to_ndarray(format="rgb24")
                    assert rgb.shape == (480,640,3)
                    j = str(offset+len(buf))
                    if j in hashes[view]:
                        assert hashlib.sha256(rgb.tobytes()).hexdigest() == hashes[view][j]
                        checked += 1
                    buf.append(rgb)
                    if len(buf)==16 or i+1==v.frames:
                        x = torch.from_numpy(np.stack(buf)).float()/255
                        images[offset:offset+len(buf)] = resize_with_pad_torch(x,224,224).permute(0,3,1,2).numpy()
                        offset += len(buf)
                        buf.clear()
                assert not buf and i+1 == v.frames
            print("VIDEO",view,offset,flush=True)
        images.flush()
        assert offset == n and checked == 540
        return images
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        views = dict(zip(VIEWS,pool.map(decode,VIEWS),strict=True))
    ds=LeRobotDataset("local/"+root.name,root=root,video_backend="pyav",
                      delta_timestamps={ACTION:[i/30 for i in range(H)]})
    for i in range(180):
        for at in (int(a[i]),int(b[i]-1)):
            s=ds[at]
            idx=np.arange(H)+at
            assert s["task"]==tasks[i] and torch.equal(s[OBS_STATE],state[at])
            assert np.array_equal(s["action_is_pad"].numpy(),idx>=b[i])
            assert torch.equal(s[ACTION],action[np.minimum(idx,b[i]-1)])
            for v in VIEWS:
                ref=resize_with_pad_torch(s[v].unsqueeze(0),224,224)[0]
                torch.testing.assert_close(torch.from_numpy(views[v][at]).float(),ref,atol=.0003,rtol=0)
    write(cache/"complete.json", dict(frames=n, episodes=len(rows), windows_checked=360, rgb_checked=1080,
          max_tokens=int(batch[OBS_LANGUAGE_ATTENTION_MASK].sum(1).max()), dataset=sha(root/"SHA256SUMS"),
          stats=sha(root/"meta/stats.json"),tokenizer=sha(tokenizer),mapping=sha(Path(__file__)),
          numeric=sha(cache/"numeric.pt"),prompts=text,images="LeRobot resize_with_pad_torch 224 CHW float16"))
    print("PASS", cache, flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("cache",type=Path)
    p.add_argument("tokenizer",type=Path)
    args=p.parse_args()
    torch.set_num_threads(2)
    prepare(args.root.resolve(), args.cache.resolve(), args.tokenizer.resolve())
