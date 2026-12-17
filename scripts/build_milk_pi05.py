"""Offline only. Build the reviewed 2026-12-14 LeRobot v3 pilot from six local sessions."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import shlex
import struct

import av
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data/collection/milk_v1'
QC = ROOT / 'outputs/P3-02'
RET = 'milk_retake_20261214-21-24-23-690159'
PLAN = QC / 'blue_20261214_60/provisional_180.csv'
VIEWS = {'third':'fixed', 'wrist':'wrist'}
IDS = (341,342,343,345)
SCALE = np.array([np.pi/180000]*6 + [1e-6])
FPS = 30
TASKS = [f'Pick up the {c} milk carton and place it in the tray.' for c in ('blue','yellow','red')]
TARGET = ROOT / 'data/collection/milk_pi05_v1'

def load(path):
    return json.loads(path.read_text())

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+'\n')

def csv_write(path, rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def plan():
    reviews={}
    for color in ['blue','red','yellow']:
        file=QC/f'{color}_20261214_60/{color}_review.jsonl'
        for r in map(json.loads,file.read_text().splitlines()):
            reviews[r['session_id'],r['episode_index']]=r
    metrics=load(QC/'retake_20261214/metrics.json')
    ret=load(RAW/'补录'/RET/'meta/piper_capture.json')['episodes']
    for e,m in zip(ret,metrics,strict=True):
        assert e['slot']==m['slot']==e['episode_index']+1 and e['frames']==m['frames']
        assert e['outcome']=='pending_review' and m['grip_interval'] and m['release_to_end_s']>=1
        # Verified from the two contact sheets per group and the reset sequence in slot 19.
        expected=[('blue','蓝红黄')]+[('blue','黄红蓝')]*10+[('blue','红蓝黄')]*10+[
            ('yellow','红蓝黄')]*10+[('yellow','红黄蓝'),('yellow','蓝黄红')]+[
            ('yellow','黄蓝红')]*2+[('red','黄蓝红')]*2
        assert (e['color'],e['left_to_right'])==expected[e['episode_index']]
        reviews[RET,e['episode_index']]=dict(slot=e['slot'],color=e['color'],observed_order=e['left_to_right'],
            visual_candidate=True,candidate_start_frame=m['first_tx_frame'],candidate_end_exclusive=e['frames'],
            release_estimate_frame=m['grip_interval'][1],review_note='开头人工复位，裁掉至首次完整发送回显' if e['slot']==19 else '')
    selected={}
    with PLAN.open(encoding='utf-8-sig') as f:
        for q in csv.DictReader(f):
            if q['retake_slot']:
                source=RET,int(q['retake_slot'])-1
                assert ret[source[1]]['retake_id']==q['quota_id']
            else:
                source=q['session_id'],int(q['episode_index'])
            r=reviews[source]
            assert source not in selected and r['visual_candidate']
            assert (q['color'],q['layout'])==(r['color'],r['observed_order'])
            selected[source]=q['quota_id']
    counts=Counter((reviews[k]['color'],reviews[k]['observed_order']) for k in selected)
    assert len(reviews)==217 and len(set(selected.values()))==len(selected)==180
    assert len(counts)==18 and set(counts.values())=={10}
    return reviews,selected

def commands(path,obs,ts):
    """Take first all-new TX group within 1/30 s, otherwise hold the last complete group."""
    assert obs['source']=='local_socketcan_echo' and not obs['error']
    events=list(map(json.loads,path.read_text().splitlines()))
    assert len(events)==obs['events']
    pos=[i for i,e in enumerate(events) if e['can_id'] in IDS]
    assert [events[i]['can_id'] for i in pos]==list(IDS)*(len(pos)//4)
    lines=np.array(pos).reshape(-1,4)
    stamp=np.array([events[i]['timestamp_ns'] for i in pos]).reshape(-1,4)
    assert np.all(np.diff(stamp.ravel())>=0) and stamp[0,0]>=obs['window_start_ns']
    raw=[bytes.fromhex(events[i]['data_hex']) for i in pos]
    values=np.array([struct.unpack('>7i',b''.join(raw[j:j+4])[:28]) for j in range(0,len(raw),4)])
    future=np.searchsorted(stamp[:,0],ts,side='right')
    past=np.searchsorted(stamp[:,-1],ts,side='right')-1
    ok=(future<len(lines)) & (stamp[future.clip(max=len(lines)-1),-1]-ts<=10**9//FPS)
    pick=np.where(ok,future,past)
    assert np.all(pick>=0) and np.all(np.diff(pick)>=0)
    return (values[pick]*SCALE).astype('float32'),lines[pick]+1,stamp[pick],ok

def stats(a):
    a=np.asarray(a).reshape(len(a),-1)
    data={k:getattr(a,k)(axis=0).tolist() for k in ('min','max','mean','std')}
    data['count']=[len(a)]
    for n,q in zip([1,10,50,90,99],np.quantile(a,[.01,.1,.5,.9,.99],axis=0),strict=True):
        data[f'q{n:02d}']=q.tolist()
    return data

def image_stats(hist):
    n=hist.sum(1)
    assert n.min()==n.max() and n.min()>0
    x=np.arange(256)/255.
    mu=hist@x/n
    def quantile(p):
        return x[(hist.cumsum(axis=1)>((n-1)*p)[:,None]).argmax(axis=1)]
    out=dict(min=quantile(0),max=quantile(1),mean=mu,std=np.sqrt((hist@(x*x)/n-mu**2).clip(min=0)))
    out.update({f'q{pct:02d}':quantile(pct/100) for pct in (1,10,50,90,99)})
    return {k:v[:,None,None].tolist() for k,v in out.items()}|{'count':[int(n[0])]}

def video_path(d,v,i=0):
    return d/'videos'/f'observation.images.{v}'/'chunk-000'/f'file-{i:03d}.mp4'

def remux(src,dst,spans):
    """Copy full packets, rebase PTS on each shard. No frame interpolation or re-encoding."""
    dst.parent.mkdir(exist_ok=True,parents=True)
    h=hashlib.sha256()
    with av.open(str(src)) as inp,av.open(str(dst),'w') as out:
        v=inp.streams.video[0]
        assert v.average_rate==FPS and v.width==640 and v.height==480
        outv=out.add_stream_from_template(v,opaque=True)
        step=int(1/v.time_base/FPS)
        start={a for a,b in spans}
        keep=np.zeros(v.frames,dtype=bool)
        for a,b in spans:
            keep[a:b]=True
        count=0
        for i,p in enumerate(inp.demux(v)):
            if p.pts is None:
                continue
            assert p.pts==p.dts==i*step
            if not keep[i]:
                continue
            if i in start:
                assert p.is_keyframe
            h.update(bytes(p))
            p.pts=p.dts=count*step
            p.stream=outv
            out.mux(p)
            count+=1
        assert count==sum(b-a for a,b in spans)
    with av.open(str(dst)) as f:
        hh=hashlib.sha256()
        for p in f.demux(video=0):
            if p.pts is not None:
                hh.update(bytes(p))
        assert hh.digest()==h.digest() and f.streams.video[0].frames==count

def build(out):
    config = (ROOT/'configs/.env.boxes').read_text()
    settings = dict(s.split('=',1) for s in shlex.split(config,comments=True) if '=' in s)
    cameras = {'third':settings['THIRD_SERIAL'], 'wrist':settings['WRIST_SERIAL']}
    reviews,selected=plan()
    out.mkdir(parents=True,exist_ok=False)
    audit=out/'audit'
    audit.mkdir()
    items,excluded,tables,maps,episodes=[],[],[],[],[]
    files={}
    base=RAW/'补录'/RET
    info=load(base/'meta/info.json')
    idx=0
    for shard,session in enumerate(sorted({s for s,i in selected})):
        d,=RAW.glob('*/'+session)
        m=load(d/'meta/piper_capture.json')
        assert not m['synthetic'] and m['finished_at'] and not m.get('finalize_error') and m['camera_serials']==cameras
        assert m['fps']==FPS
        raw=pq.read_table(d/'data')
        task_table={e['task_index']:e['task'] for e in pq.read_table(d/'meta/tasks.parquet').to_pylist()}
        bounds=pq.read_table(d/'meta/episodes')
        spans=[]
        local=0
        for src in d.rglob('*'):
            if src.is_file() and src.suffix in ('.json','.jsonl','.parquet','.mp4'):
                files[str(src.relative_to(RAW))]=digest(src)
        for e in m['episodes']:
            orig=e['episode_index']
            key=session,orig
            r=reviews[key]
            desc=dict(session=session,source_episode=orig,source_slot=e['slot'],color=e['color'],
                      layout=r['observed_order'],review_note=r['review_note'])
            if key not in selected:
                reason='未通过画面复核' if not r['visual_candidate'] else ('已被补录替换' if e['color']=='red' else '同布局超出配额')
                excluded.append(desc|dict(reason=reason))
                continue
            assert e['outcome']=='pending_review' and e['color']==r['color'] and e['slot']==r['slot']
            assert e['task']==f"Pick up the {e['color']} milk carton and place it in the tray."
            obs=e['tx_observation']
            a=max(obs['first_frame_with_all_ids'],r['candidate_start_frame'])
            a+=a%2  # AV1 source GOP=2, starts anew at each episode.
            offset=bounds['dataset_from_index'][orig].as_py()
            for v in VIEWS:
                assert round(bounds[f'videos/observation.images.{v}/from_timestamp'][orig].as_py()*FPS)==offset
            full=raw.slice(offset,e['frames'])
            assert np.all(np.asarray(full['episode_index'])==orig)
            assert np.array_equal(np.asarray(full['frame_index']),np.arange(len(full)))
            assert set(np.asarray(full['task_index']))=={next(k for k,v in task_table.items() if v==e['task'])}
            tx=d/obs['path']
            end_tx=json.loads(tx.read_text().splitlines()[-1])['timestamp_ns']
            b=min(r['candidate_end_exclusive'],int(np.searchsorted(np.asarray(full['timestamp.state_ns']),end_tx))+4)
            n=b-a
            release=r['release_estimate_frame']-a
            assert 30<release<n-25 and n>=100
            sl=full.slice(a,n)
            ts,tf,tw=[np.asarray(sl['timestamp.'+k+'_ns']) for k in ('state','cam_third','cam_wrist')]
            assert all(np.all((np.diff(t)>0)&(np.diff(t)<70000000)) for t in (ts,tf,tw))
            assert np.all(np.maximum(tw,tf)<=ts) and np.max(np.abs(tf-tw))<40000000
            action,lines,stamps,future=commands(tx,obs,ts)
            state=np.asarray(sl['observation.state'].to_pylist(),dtype=np.float32)
            leader=np.asarray(sl['action.joint_absolute'].to_pylist())
            delta=np.abs(action-leader)
            age=(ts-stamps[:,-1])/1e6
            held=age>100
            assert np.isfinite(state).all() and np.isfinite(action).all()
            assert np.ptp(state[:,6])>.02 and np.ptp(action[:,6])>.02
            assert np.allclose(action[held],leader[held],atol=1e-6,rtol=0),key
            ei=len(items)
            items.append(dict(episode_index=ei,quota_id=selected[key],**desc,task=e['task'],source_from=a,source_to_exclusive=b,
                length=n,release_estimate=release,tx_file=obs['path'],hold_frames=int((~future).sum()),
                max_hold_ms=round(float(age.max()),2),max_camera_skew_ms=round(float(abs(tf-tw).max()/1e6),2),
                max_delta_to_leader_rad=round(float(delta[:,:6].max()),5),max_delta_to_leader_m=round(float(delta[:,6].max()),6)))
            spans.append((offset+a,offset+b))
            tab=pa.table({'observation.state':pa.FixedSizeListArray.from_arrays(state.flatten(),7),
                          'action':pa.FixedSizeListArray.from_arrays(action.flatten(),7),
                          'timestamp':np.arange(n,dtype=np.float32)/FPS,'frame_index':np.arange(n),
                          'episode_index':np.full(n,ei),'index':np.arange(idx,idx+n),
                          'task_index':np.full(n,TASKS.index(e['task']))})
            tables.append(tab)
            maps.append(pa.table(dict(index=tab['index'],episode_index=tab['episode_index'],frame_index=tab['frame_index'],
                 source_frame=np.arange(a,b),source_video_frame=np.arange(offset+a,offset+b),
                 state_ns=ts,fixed_receive_ns=tf,wrist_receive_ns=tw,first_future=future,
                 tx_lines_1based=lines.tolist(),tx_echo_ns=stamps.tolist())))
            ep={'episode_index':ei,'tasks':[e['task']],'length':n,'data/chunk_index':0,'data/file_index':0,
                'dataset_from_index':idx,'dataset_to_index':idx+n,'meta/episodes/chunk_index':0,'meta/episodes/file_index':0}
            for v in VIEWS.values():
                prefix='videos/observation.images.'+v+'/'
                ep.update({prefix+'chunk_index':0,prefix+'file_index':shard,prefix+'from_timestamp':local/FPS,
                           prefix+'to_timestamp':(local+n)/FPS})
            for k in tab.column_names:
                ep.update({f'stats/{k}/{sk}':sv for sk,sv in stats(tab[k].to_pylist()).items()})
            episodes.append(ep)
            idx+=n
            local+=n
        for v,name in VIEWS.items():
            remux(video_path(d,v),video_path(out,name,shard),spans)
        print('shard',shard,session,len(spans),local,flush=True)
    assert len(items)==180 and len(excluded)==37
    csv_write(audit/'episodes.csv',items)
    csv_write(audit/'excluded.csv',excluded)
    save(audit/'source_sha256.json',files)
    pq.write_table(pa.concat_tables(maps),audit/'frame_map.parquet',compression='zstd')
    data=pa.concat_tables(tables)
    (out/'data/chunk-000').mkdir(parents=True)
    pq.write_table(data,out/'data/chunk-000/file-000.parquet',compression='zstd')
    (out/'meta/episodes/chunk-000').mkdir(parents=True)
    (out/'meta/tasks.parquet').write_bytes((base/'meta/tasks.parquet').read_bytes())
    assert [r['task'] for r in sorted(pq.read_table(out/'meta/tasks.parquet').to_pylist(),key=lambda x:x['task_index'])]==TASKS
    features=info['features']
    info['features']={k:features[k] for k in data.column_names}
    for v,name in VIEWS.items():
        info['features']['observation.images.'+name]=features['observation.images.'+v]
    for k in ('observation.state','action'):
        features[k]['names']=[f'joint_{j}_rad' for j in range(1,7)]+['gripper_m']
    info.update(total_frames=len(data),total_episodes=len(items),splits={'train':f'0:{len(items)}'},video_files_size_in_mb=500,data_files_size_in_mb=100)
    save(out/'meta/info.json',info)
    save(audit/'numeric_stats.json',{k:stats(data[k].to_pylist()) for k in data.column_names})
    save(audit/'episode_metadata.json',episodes)
    print('kept',len(items),len(data),'held',sum(x['hold_frames'] for x in items),flush=True)

def decode_shard(job):
    out,episodes,v,j=job
    k='observation.images.'+v
    rows=[e for e in episodes if e['videos/'+k+'/file_index']==j]
    histograms={}
    checks={}
    with av.open(str(video_path(out,v,j))) as stream:
        stream.streams.video[0].thread_count=2
        frames=iter(stream.decode(video=0))
        pos=0
        for row in rows:
            h=np.zeros((3,256),dtype=np.int64)
            ei=row['episode_index']
            n=row['length']
            assert round(row['videos/'+k+'/from_timestamp']*FPS)==pos
            for i in range(n):
                frame=next(frames)
                assert abs(frame.time-pos/FPS)<1e-6 and (frame.width,frame.height)==(640,480)
                check=i in (0,n//2,n-1)
                if i%10==0 or check:
                    rgb=frame.to_ndarray(format='rgb24')
                    if check:
                        checks[row['dataset_from_index']+i]=hashlib.sha256(rgb.tobytes()).hexdigest()
                    if i%10==0:
                        for c in range(3):
                            h[c]+=np.bincount(rgb[::4,::4,c].ravel(),minlength=256)
                pos+=1
            histograms[ei]=h
        assert next(frames,None) is None and pos==stream.streams.video[0].frames
    return k,histograms,checks

def finish(out):
    from concurrent.futures import ThreadPoolExecutor
    audit=out/'audit'
    episodes=load(audit/'episode_metadata.json')
    numeric=load(audit/'numeric_stats.json')
    checks={}
    jobs=[(out,episodes,v,j) for j in range(6) for v in VIEWS.values()]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for key,hist,hashes in pool.map(decode_shard,jobs):
            print('decoded',key,len(hist),flush=True)
            for i,h in hist.items():
                episodes[i].update({f'stats/{key}/{sk}':sv for sk,sv in image_stats(h).items()})
            checks.setdefault(key,{}).update(hashes)
            checks.setdefault('hist_'+key,np.zeros((3,256),dtype=np.int64))
            checks['hist_'+key]+=sum(hist.values())
    for v in VIEWS.values():
        k='observation.images.'+v
        numeric[k]=image_stats(checks.pop('hist_'+k))
    save(audit/'rgb_sha256.json',checks)
    save(out/'meta/stats.json',numeric)
    pq.write_table(pa.Table.from_pylist(episodes),out/'meta/episodes/chunk-000/file-000.parquet',compression='zstd')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path,nargs='?',default=TARGET)
    args=parser.parse_args()
    build(args.output)
    finish(args.output)
