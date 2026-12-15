#!/usr/bin/env bash
# Run from the GPU project root. Without an explicit group, only check the inputs.
set -euo pipefail
umask 077
mode=${1:-check}
case "$mode" in check|B|D|chain) ;; *) echo 'usage: run_milk_bd.sh [check|B|D|chain]' >&2; exit 64;; esac
P=$PWD
S=${P%/*}/pi05-shared
id=20261215
J=$P/outputs/P5-03/$id
B=$P/outputs/P5-03/B_$id
K=$P/outputs/P5-04/$id
SUB=$B/outputs/P7-01/$id/B
out=$P/checkpoints/B_$id
cache=${PIPERX_CACHE:-/tmp/px15-8e16-milk-v1}
data=$P/data/collection/milk_pi05_v1
model=$P/checkpoints/pi05_base-22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0
tokenizer=$S/openpi-cache/big_vision/paligemma_tokenizer.model
source "$S/activate.sh" piper-lerobot
source "$P/.envs/lerobot-cu128-t28/bin/activate"
export TORCH_HOME="$K/torch" OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
unset PYTHONOPTIMIZE
(cd "$B" && sha256sum --quiet -c frozen.sha256)
test -s "$cache/complete.json"
python - "$B" "$K" "$cache" <<'PY'
import hashlib,json,sys
from pathlib import Path
b,k,cache=map(Path,sys.argv[1:])
def read(p):
    return json.loads(p.read_text())
def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()
ref=read(b/'inputs_B.json')
plan=read(k/'probe/plan.json')
probe=read(k/'probe/finished.json')
assert (ref['episodes'],ref['frames'],ref['windows'],ref['starts'])==(90,26394,183,96000)
assert ref['cache']['group']=='B' and ref['cache']['dataset']==plan['release']==read(cache/'complete.json')['dataset']
assert plan['script']==sha(k/'train_milk_act.py') and plan['backbone']==sha(k/'torch/hub/checkpoints/resnet18-f37072fd.pth')
assert probe['step']==10 and probe['max_reload_error']<=1e-6 and min(probe['max_pair_joint_delta_rad'])>0
assert probe['sha256']==sha(k/'probe/step_000010.safetensors')
print('B inputs and D CPU probe verified')
PY
[[ "$mode" != check ]] || exit 0
deadline=${PIPERX_DEADLINE:?set the authorized allocation deadline}
[[ "$deadline" =~ ^[0-9]+$ ]] || exit 64
((deadline<=1797558600 && deadline>$(date +%s)+300)) || exit 75
if [[ "$mode" == chain ]]; then
    exec 8>"$K/bd.lock"
    flock -n 8 || exit 73
    echo "$$" > "$K/bd.pid"
    phase_status() { date -u "+%FT%TZ $1" | tee -a "$K/bd.status"; }
    trap 'rc=$?; phase_status "exit=$rc"' EXIT
    phase_status waiting_for_A
    # The A launcher holds this lock through its final offline verification.
    flock -w "$((deadline-$(date +%s)))" "$J/queue.lock" true
    phase_status B
    bash "$0" B
    phase_status B_pass
    phase_status D
    if [[ ! -s "$P/checkpoints/D_$id/finished.json" ]]; then
        bash "$0" D
    fi
    python - "$P/checkpoints/D_$id" <<'VERIFY'
import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1])
result=json.loads((root/"finished.json").read_text())
assert result["step"]==6000 and result["max_reload_error"]<=1e-5
assert min(result["max_pair_joint_delta_rad"])>0
with (root/"step_006000.safetensors").open("rb") as f:
    assert hashlib.file_digest(f,"sha256").hexdigest()==result["sha256"]
VERIFY
    phase_status D_pass
    exit 0
fi
exec 9<"$P/outputs/P5-02/$id/gpu.lock"
flock -n 9 || exit 73
export CUDA_VISIBLE_DEVICES=0
python - "$J" <<'PY'
import json,sys
from pathlib import Path
for group in ("C","A"):
    report=json.loads((Path(sys.argv[1])/f"verified_{group}.json").read_text())
    assert report['group']==group and report['passed'] and report['step']==6000
PY
run() {
    local sec=$((deadline-$(date +%s)))
    ((sec>300)) || return 75
    timeout --kill-after=30s "${sec}s" python -Bu "$@"
}
if [[ "$mode" == D ]]; then
    python - "$B/verified_B.json" <<'VERIFY'
import json,sys
with open(sys.argv[1]) as f:
    r=json.load(f)
assert r["group"]=="B" and r["step"]==6000 and r["passed"]
VERIFY
    test ! -e "$P/checkpoints/D_$id"
    ((deadline-$(date +%s)>7200)) || exit 75
    run "$K/train_milk_act.py" --mode train --out "$P/checkpoints/D_$id" --deadline "$deadline" \
        --data "$data" --cache "$cache" >>"$K/train.log" 2>&1
    exit 0
fi
common=(--data "$data" --cache "$cache" --base "$model" --tokenizer "$tokenizer" --subset "$SUB")
phase() {
    local stage=$1
    shift
    date -u "+%FT%TZ $stage" >>"$B/status.log"
    run "$B/scripts/train_milk_pi05.py" "${common[@]}" --deadline "$deadline" --steps 6000 \
        --batch 16 --lr 0.000025 --seed 20261215 "$@" >>"$B/$stage.log" 2>&1
}
if [[ ! -s "$B/probe/probe.json" ]]; then
    ((deadline-$(date +%s)>19000)) || exit 75
    phase probe --mode probe --out "$B/probe"
fi
python - "$B" <<'PY'
import json,sys
from pathlib import Path
b=Path(sys.argv[1])
probe=json.loads((b/'probe/probe.json').read_text())
assert probe['cache']==json.loads((b/'inputs_B.json').read_text())['cache']
assert probe['chosen']['batch']==4 and probe['restored_max_error']<=1e-5
PY
if [[ ! -s "$out/latest.json" ]]; then
    phase cold_start --mode train --out "$out" --probe "$B/probe/probe.json" --pause-at-ten
fi
if [[ ! -s "$out/finished.json" ]]; then
    phase resume --mode train --out "$out" --probe "$B/probe/probe.json" --resume
fi
run "$B/scripts/verify_milk_run.py" "${common[@]}" --run "$out" --group B --logs "$B" \
    --source "$B/scripts" --report "$B/verified_B.json" --config "$B/configs/experiments/milk_v1.json" >>"$B/verify_B.log" 2>&1
