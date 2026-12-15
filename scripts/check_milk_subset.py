"""CPU verification of A/B against the immutable v1 Parquet rows and image cache."""
import argparse
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import torch

from train_milk_pi05 import Pool
from pi05_data import VIEWS, ACTION, OBS_STATE, read, write

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("data","cache","tokenizer","subset","report"):
        p.add_argument("--"+key, type=Path, required=True)
    args = p.parse_args()
    args.seed = 20261215
    pool = Pool(args)
    rows = read(args.subset/"selection.json")["episodes"]
    table = pq.read_table(args.data/"data")
    ep = np.asarray(table["episode_index"])
    raw = torch.tensor(table[ACTION].to_pylist())
    state = torch.tensor(table[OBS_STATE].to_pylist())
    source = pool.image_rows
    for i, row in enumerate(rows):
        np.testing.assert_array_equal(source[pool.start[i]:pool.end[i]], np.flatnonzero(ep == row["episode"]))
    # Verify both sides of every episode boundary plus the exact training seed's 96k starts.
    ids = torch.cat([pool.random(16) for _ in range(6000)])
    assert len(torch.unique(pool.ep[ids])) == 90
    assert np.isin(ep[source[ids.numpy()]], [r["episode"] for r in rows]).all()
    for idx in torch.cat([pool.start,pool.end-1,pool.fixed]).split(4):
        b = pool.get(idx,device="cpu")
        ref = source[idx.numpy()]
        for v in VIEWS:
            np.testing.assert_array_equal(b[v].numpy(),pool.images[v][ref])
        future = idx[:,None]+torch.arange(50)
        stop = pool.end[pool.ep[idx]][:,None]
        assert torch.equal(b["action_is_pad"], future >= stop)
        expected = raw[source[torch.minimum(future,stop-1).numpy()]]
        torch.testing.assert_close(pool.adapter.physical(b[ACTION]), expected, atol=1e-6, rtol=0)
        sample,_ = pool.adapter.encode(state[ref], [rows[j]["task"] for j in pool.ep[idx].tolist()])
        for k,x in sample.items():
            assert torch.equal(x,b[k])
    report = dict(cache=pool.audit, starts=len(ids), windows=len(rows)*2+3, episodes=len(rows),
                  frames=len(source), fixed_parent_indices=ep[source[pool.fixed.numpy()]].tolist())
    write(args.report, report)
    print(report)
