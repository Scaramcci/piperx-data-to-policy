"""Score v1 trajectories using training-independent motion, timing and endpoint evidence."""
import csv
import json
from collections import defaultdict, Counter
from pathlib import Path

import cv2
import numpy as np
import pyarrow.parquet as pq

from audit_pi05_release import digest, require

REVIEW = Path("outputs/P3-03/review_20261215")
V1 = Path("data/collection/milk_pi05_v1")
OUT = Path("outputs/P4-04/score_20261215")
AUDIT = Path("outputs/P4-04/audit_20261215")


def read_csv(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def center(frame, color):
    h,s,v=cv2.split(frame)
    if color=="blue":
        mask=(h>=88)&(h<=123)&(s>=95)
    elif color=="yellow":
        mask=(h>=12)&(h<=36)&(s>=110)
    else:
        mask=((h<9)|(h>168))&(s>=105)
    _,_,boxes,centers=cv2.connectedComponentsWithStats((mask&(v>=55)).astype("uint8"))
    if len(boxes)<2:
        return None
    j=1+boxes[1:,4].argmax()
    if boxes[j,4]<300:
        return None
    return centers[j]


def displacement(base, target):
    views=[cv2.cvtColor(cv2.imread(str(REVIEW/"frames"/f"{base}_{k}.png")),cv2.COLOR_BGR2HSV) for k in [0,5]]
    d=[]
    for c in ("blue","yellow","red"):
        if c==target:
            continue
        a,b=[center(v,c) for v in views]
        if a is None or b is None:
            return None
        d.append(float(np.linalg.norm(a-b)))
    return max(d)


def features(q,release):
    # Search before the annotated release only. Count sustained re-openings followed by another closure.
    g=q[:release,6]
    opened=np.flatnonzero(g>=.052)
    if not len(opened):
        return None
    closed=np.flatnonzero((np.arange(len(g))>opened[0])&(g<=.047))
    if not len(closed):
        return None
    close=int(closed[0])
    later=np.flatnonzero((np.arange(len(g))>=close+6)&(g>=.053))
    retry=bool(len(later) and (g[later[0]+6:]<=.047).sum()>=6)
    moved=np.linalg.norm(q[6:release,:6]-q[:release-6,:6],axis=1)
    pause=float((moved<.01).mean())
    return close,retry,pause


def score():
    key=json.loads((REVIEW/"key.json").read_text())
    require(key["release"]==digest(V1/"SHA256SUMS"),"dataset")
    reviews={r["blind_id"]:r for r in read_csv(REVIEW/"frame_review.csv")}
    calibration={int(r["v1_index"]) for r in key["rows"] if r["role"]=="calibration" and r["v1_index"] is not None}
    require(len(calibration)==23,"calibration count")
    meta=read_csv(V1/"audit/episodes.csv")
    metrics=read_csv(AUDIT/"episode_metrics.csv")
    t=pq.read_table(V1/"data")
    ep=np.asarray(t["episode_index"])
    q=np.asarray(t["observation.state"].to_pylist())
    records=[]
    for i,(m,r) in enumerate(zip(meta,metrics,strict=True)):
        require(int(r["episode_index"])==int(m["episode_index"])==i and
                r["parent_id"]==m["session"]+"/"+m["source_episode"],"misaligned parent")
        rel=int(m["release_estimate"])
        feat=features(q[ep==i],rel)
        d=displacement(i,r["color"])
        records.append(dict(episode=i,parent=r["parent_id"],color=r["color"],layout=r["layout"],
                            frames=int(r["frames"]),close=feat[0] if feat else None,release=rel,
                            retry=feat[1] if feat else None,pause=feat[2] if feat else None,
                            accel=float(r["p95_accel_rad_s2"]),skew=float(r["max_camera_skew_ms"]),
                            hold=float(r["hold_fraction"]),neighbor_px=d))
    values={k:np.array([records[i][k] for i in sorted(calibration) if records[i][k] is not None])
            for k in ("pause","accel","skew","hold","neighbor_px")}
    # Empirical ranks estimated on calibration examples only. Equal weight for timing, smoothness, pauses.
    threshold=max(5.,float(np.quantile(values["neighbor_px"],.95)))
    for r in records:
        rank={k:float(np.mean(values[k]<r[k])) if r[k] is not None else 1. for k in values}
        r["neighbor_flag"]=r["neighbor_px"] is None or r["neighbor_px"]>threshold
        r["review"]=bool(r["neighbor_flag"] or r["retry"] is not False)
        r["cost"]=rank["accel"]+rank["pause"]+.5*(rank["skew"]+rank["hold"])+4*r["review"]
    return records,dict(threshold_px=threshold,calibration=sorted(calibration),
                        distributions={k:v.tolist() for k,v in values.items()}),reviews,key


if __name__=="__main__":
    records,config,reviews,key=score()
    print("threshold",config["threshold_px"])
    print("review",[(r["episode"],r["retry"],r["neighbor_px"]) for r in records if r["review"]])
    for r in key["rows"]:
        obs=reviews[r["blind_id"]]
        if r["v1_index"] is None:
            print(r["blind_id"],obs["outcome"],r["role"],displacement(r["blind_id"],r["color"]))
        else:
            require(obs["picked"]==r["color"] and obs["outcome"]=="upright",r["blind_id"])


def choose(rows, a_ids):
    from itertools import combinations

    def sessions(group):
        return Counter(r["parent"].split("/")[0] for r in group)

    def duration(group):
        return sum(r["frames"] for r in group)

    cells=defaultdict(list)
    for r in rows:
        cells[r["color"],r["layout"]].append(r)
    require(len(cells)==18 and all(len(v)==10 for v in cells.values()),"bad cells")
    chosen,coverage=[],[]
    for cell,group in sorted(cells.items()):
        a=[r for r in group if r["episode"] in a_ids]
        require(len(a)==5, "A mismatch")
        eligible=[r for r in group if not r["review"]]
        require(len(eligible)>=5, f"insufficient clear episodes: {cell}")

        def key(group):
            return (sum((sessions(a)-sessions(group)).values()),
                    max(0,10*abs(duration(group)-duration(a))-duration(a)),
                    sum(r["cost"] for r in group),tuple(sorted(r["parent"] for r in group)))
        b=min(combinations(eligible,5),key=key)
        chosen.extend(r["episode"] for r in b)
        coverage.append(dict(color=cell[0],layout=cell[1],frames_a=duration(a),frames_b=duration(b),
                             source_mismatch=key(b)[0],session_a=sessions(a),session_b=sessions(b),
                             cost_a=sum(r["cost"] for r in a),cost_b=sum(r["cost"] for r in b)))
    return sorted(chosen),coverage


def freeze():
    from milk_subset import select, V1 as release, SEED
    records,config,reviews,key=score()
    a, *_=select(V1)
    a_ids={r["episode"] for r in a["episodes"]}
    require(a_ids==set(json.loads((AUDIT/"audit.json").read_text())["A_candidate"]),"A drift")
    require(len(reviews)==len(key["rows"])==52, "reference incomplete")
    for r in key["rows"]:
        obs=reviews[r["blind_id"]]
        if r["v1_index"] is not None:
            require(obs["picked"]==r["color"] and obs["outcome"]=="upright",r["blind_id"])
    chosen,coverage=choose(records,a_ids)
    rule=dict(version="v1-motion-1",group="B",dataset=release,seed=SEED,selected=chosen,
              config=config,code=digest(Path(__file__)),reference=digest(REVIEW/"key.json"),
              reviews=digest(REVIEW/"frame_review.csv"),metrics=digest(AUDIT/"episode_metrics.csv"),
              overlap=len(set(chosen)&a_ids),coverage=coverage,
              match_order=["exclude uncertain","min session mismatch","min duration excess past 10%",
                           "min calibration rank cost","lexical parent IDs"],
              cost="rank(accel)+rank(pause)+0.5*rank(skew)+0.5*rank(hold); review veto",
              review_flags=[r["episode"] for r in records if r["review"]])
    folder=Path("outputs/P7-01/20261215/B")
    folder.mkdir(exist_ok=False,parents=True)
    OUT.mkdir(exist_ok=False,parents=True)
    with (OUT/"metrics.csv").open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=[*records[0],"in_A","in_B"])
        writer.writeheader()
        for r in records:
            writer.writerow(dict(r,in_A=r["episode"] in a_ids,in_B=r["episode"] in chosen))
    path=folder/"quality.json"
    path.write_text(json.dumps(rule,ensure_ascii=False,allow_nan=False,indent=2)+"\n")
    desc,stats,*_=select(V1,path)
    for name,obj in (("selection",desc),("stats",stats)):
        (folder/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2)+"\n")
    print(desc["frames"],desc["sessions"],"overlap",rule["overlap"])
    print("mismatch",sum(r["source_mismatch"] for r in coverage),"durations outside 10%",
          sum(abs(r["frames_b"]/r["frames_a"]-1)>.1 for r in coverage))
    for k in ("pause","accel","skew","hold","frames"):
        print(k,*[np.mean([r[k] for r in records if r["episode"] in ids]) for ids in (a_ids,chosen)])
    print("hashes",digest(folder/"selection.json"),digest(folder/"stats.json"))


if __name__=="__main__":
    freeze()
