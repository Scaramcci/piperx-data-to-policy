"""Extract reference sheets and first/last fixed-camera views from the original captures."""
import csv
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import av
import cv2
import numpy as np
import pyarrow.parquet as pq

RAW = Path("data/collection/milk_v1")
V1 = RAW.with_name("milk_pi05_v1")
REVIEW = Path("outputs/P3-03/review_20261215")
OUT = REVIEW/"frames"


def events(g):
    # A cycle starts with an open hand, followed by closure and reopening.
    pairs = []
    opened = False
    close = None
    for i, x in enumerate(g):
        if x >= .055:
            if close is not None:
                pairs.append([close,i])
                close = None
            opened = True
        if opened and x <= .048:
            opened,close = False,i
    return pairs


def extract(folder):
    meta = pq.read_table(folder/"meta/episodes").to_pylist()
    state = np.asarray(pq.read_table(folder/"data",columns=["observation.state"])["observation.state"].to_pylist())
    need, output = {}, {}
    for episode in meta:
        e = episode["episode_index"]
        name = f"{folder.name}/{e}"
        if name not in mapping and name not in review:
            continue
        row = mapping.get(name)
        begin,end = episode["dataset_from_index"],episode["dataset_to_index"]
        if row:
            begin,end = begin+int(row["source_from"]),begin+int(row["source_to_exclusive"])
            assert end-begin==int(row["length"])
        grip = state[begin:end,6]
        pairs = events(grip)
        c,r = max(pairs,key=lambda p:p[1]-p[0]) if pairs else (len(grip)//3,2*len(grip)//3)
        times = [0,max(0,c-7),c,(c+r)//2,r,len(grip)-1]
        output[name] = dict(episode=int(row["episode_index"]) if row else None, frames=len(grip),
                            pairs=pairs, snapshots=times)
        for k in (range(6) if name in review else (0,5)):
            need.setdefault(begin+times[k],[]).append((name,k))
    shots = {}
    with av.open(str(next((folder/"videos/observation.images.third").rglob("*.mp4")))) as v:
        v.streams.video[0].thread_count=3
        for i,frame in enumerate(v.decode(video=0)):
            if i in need:
                img = frame.to_ndarray(format="bgr24")
                for name,k in need.pop(i):
                    if k in (0,5):
                        base = str(output[name]["episode"]) if name in mapping else review[name]
                        assert cv2.imwrite(str(OUT/f"{base}_{k}.png"),img)
                    if name in review:
                        shots[name,k]=cv2.resize(img[:345,:460],(164,123),interpolation=cv2.INTER_AREA)
        assert i+1==len(state) and not need
    for name in output:
        if name in review:
            strip = np.hstack([shots[name,k] for k in range(6)])
            cv2.putText(strip,review[name],(3,117),cv2.FONT_HERSHEY_SIMPLEX,.6,(255,255,255),2)
            assert cv2.imwrite(str(OUT/(review[name]+".jpg")),strip)
    return output


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    review = {r["parent"]:r["blind_id"] for r in json.loads((REVIEW/"key.json").read_text())["rows"]}
    with (V1/"audit/episodes.csv").open(encoding="utf-8-sig") as stream:
        mapping={r["session"]+"/"+r["source_episode"]:r for r in csv.DictReader(stream)}
    records={}
    with ThreadPoolExecutor(3) as pool:
        for part in pool.map(extract,sorted(RAW.glob("*/milk_*"))):
            records.update(part)
    assert set(records)==set(review)|set(mapping)
    (OUT/"events.json").write_text(json.dumps(records,indent=2))
    ids=sorted(review.values())
    for i in range(0,len(ids),10):
        sheet=np.vstack([cv2.imread(str(OUT/(n+".jpg"))) for n in ids[i:i+10]])
        assert cv2.imwrite(str(OUT/f"sheet{i}.jpg"),sheet)
