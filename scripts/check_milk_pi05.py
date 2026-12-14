"""Check the offline PiperX training export against raw TX bytes, images, metadata and LeRobot."""
import argparse
from collections import Counter
import csv
import hashlib
import importlib.metadata
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import torch
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.datasets.utils import dataset_to_policy_features
from lerobot.configs.types import FeatureType, NormalizationMode
from lerobot.processor.normalize_processor import NormalizerProcessorStep
from build_milk_pi05 import RAW, TARGET, VIEWS, FPS, IDS, load, save, digest

def check(root):
    torch.set_num_threads(2)
    audit=root/'audit'
    with (audit/'episodes.csv').open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    hashes=load(audit/'rgb_sha256.json')
    table=pq.read_table(root/'data')
    fmap=pq.read_table(audit/'frame_map.parquet')
    action=np.asarray(table['action'].to_pylist(),dtype='float32')
    state=np.asarray(table['observation.state'].to_pylist(),dtype='float32')
    assert np.array_equal(np.asarray(fmap['index']),np.arange(len(table)))
    for key in ['episode_index','frame_index','index']:
        assert np.array_equal(np.asarray(table[key]),np.asarray(fmap[key]))
    ds=LeRobotDataset('local/milk_pi05_v1',root=root,video_backend='pyav',
         delta_timestamps={'action':[i/FPS for i in range(50)]})
    assert ds.num_episodes==len(rows)==180 and len(table)==ds.num_frames
    features=dataset_to_policy_features(ds.features)
    assert sum(v.type==FeatureType.VISUAL for v in features.values())==2
    assert features['action'].shape==(7,) and features['observation.state'].shape==(7,)
    modes={FeatureType.VISUAL:NormalizationMode.IDENTITY,FeatureType.STATE:NormalizationMode.QUANTILES,
           FeatureType.ACTION:NormalizationMode.QUANTILES}
    norm=NormalizerProcessorStep.from_lerobot_dataset(ds,features,modes)
    err={}
    for k,x in [('observation.state',state),('action',action)]:
        fn=norm._normalize_action if k=='action' else lambda t,inverse:norm._normalize_observation({k:t},inverse)[k]
        t=torch.from_numpy(x)
        z=fn(t,False)
        assert torch.isfinite(z).all() and (z-t).abs().max()>.01
        err[k]=float((fn(z,True)-t).abs().max())
        assert err[k]<1e-6
    print('normalization',err,flush=True)
    # The archived bytes allow action checks without copying the entire CAN log to a server.
    payloads=[[] for _ in IDS]
    releases=[]
    idx=0
    batch={}
    srcs=set()
    episodes=pq.read_table(root/'meta/episodes')
    hold=np.asarray(fmap['first_future'])==False
    obs_ns=np.asarray(fmap['state_ns'])
    stamps=np.asarray(fmap['tx_echo_ns'].to_pylist())
    assert np.all(stamps[~hold,0]>obs_ns[~hold]) and np.all(stamps[~hold,-1]-obs_ns[~hold]<=10**9//FPS)
    assert np.all(stamps[hold,-1]<=obs_ns[hold])
    txlines=np.asarray(fmap['tx_lines_1based'].to_pylist())-1
    for i,r in enumerate(rows):
        a=idx
        b=a+int(r['length'])
        parent=(r['session'],int(r['source_episode']))
        assert parent not in srcs
        srcs.add(parent)
        assert int(r['episode_index'])==i and episodes['dataset_from_index'][i].as_py()==a and episodes['dataset_to_index'][i].as_py()==b
        assert np.all(np.asarray(table['episode_index'])[a:b]==i)
        assert np.array_equal(np.asarray(table['frame_index'])[a:b],np.arange(b-a))
        d,=RAW.glob('*/'+r['session'])
        with (d/r['tx_file']).open() as f:
            tx=list(map(json.loads,f))
        for c,code in enumerate(IDS):
            events=[tx[j] for j in txlines[a:b,c]]
            assert all(e['can_id']==code for e in events)
            assert np.array_equal([e['timestamp_ns'] for e in events],stamps[a:b,c])
            packet=[bytes.fromhex(e['data_hex']) for e in events]
            payloads[c].extend(packet)
            raw=np.frombuffer(b''.join(packet),dtype='>i4').reshape(b-a,2)
            if c<3:
                np.testing.assert_allclose(np.deg2rad(raw/1000),action[a:b,2*c:2*c+2],rtol=1e-7,atol=1e-7)
            else:
                np.testing.assert_allclose(raw[:,0]/1e6,action[a:b,6],rtol=1e-7,atol=1e-8)
        # Compare opening times without changing any timestamps or action labels.
        pos=int(r['release_estimate'])
        threshold=np.median(state[a+pos-30:a+pos-6,6])+.002
        start=a+pos-20
        def opened(x):
            return int(np.flatnonzero(x[start:b,6]>threshold)[0]+pos-20)
        sent,feedback=opened(action),opened(state)
        assert 0<=feedback-sent<=2
        releases.append(dict(episode_index=i,quota_id=r['quota_id'],release_estimate=pos,
                             command_open=sent,feedback_open=feedback,lag_frames=feedback-sent))
        for j in [a,a+(b-a)//2,b-1]:
            x=ds[j]
            assert x['task']==r['task'] and int(x['episode_index'])==i and int(x['frame_index'])==j-a
            assert np.array_equal(x['observation.state'].numpy(),state[j])
            assert np.array_equal(x['action_is_pad'].numpy(),np.arange(50)+j>=b)
            assert np.array_equal(x['action'].numpy(),action[np.minimum(j+np.arange(50),b-1)])
            for name in VIEWS.values():
                k='observation.images.'+name
                rgb=x[k]
                assert rgb.shape==(3,480,640)
                h=hashlib.sha256((rgb.permute(1,2,0).numpy()*255).round().astype('uint8').tobytes()).hexdigest()
                assert h==hashes[k][str(j)],(j,k)
            if j==a and r['color'] not in batch:
                batch[r['color']]=x
        idx=b
        if i%30==0:print('checked',i+1,flush=True)
    assert idx==len(table)
    sample=torch.utils.data.default_collate(list(batch.values()))
    assert sample['action'].shape==(3,50,7) and sample['observation.state'].shape==(3,7)
    counts=Counter((r['color'],r['layout']) for r in rows)
    assert len(counts)==18 and set(counts.values())=={10}
    output=dict(lerobot=importlib.metadata.version('lerobot'),episodes=len(rows),frames=idx,colors=dict(Counter(r['color'] for r in rows)),
        seconds=idx/FPS,independent_parents=len(srcs),source_sessions=len(set(k[0] for k in srcs)),
        train_only=True,windows_checked=3*len(rows),rgb_hash_matches=6*len(rows),horizon=50,
        batch_shape=list(sample['action'].shape),normalization_max_error=err,tx_rows_checked=len(table),
        tx_hold=int(sum(hold)),max_hold_ms=float(max(obs_ns-stamps[:,-1])/1e6),
        tx_future=int(sum(~hold)),action_min=action.min(0).tolist(),action_max=action.max(0).tolist(),
        action_state_corr=[float(np.corrcoef(action[:,j],state[:,j])[0,1]) for j in range(7)])
    output['opening_lag_frames']=dict(Counter(r['lag_frames'] for r in releases))
    save(audit/'opening_check.json',releases)
    packet_table=pa.table({'index':table['index'],**{hex(code):pa.array(col,type=pa.binary(8)) for code,col in zip(IDS,payloads,strict=True)}})
    pq.write_table(packet_table,audit/'tx_payload.parquet',compression='zstd')
    for name,expected in load(audit/'source_sha256.json').items():
        assert digest(RAW/name)==expected
    save(audit/'validation.json',output)
    print('PASS',output)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path,nargs='?',default=TARGET)
    check(p.parse_args().root.resolve())
