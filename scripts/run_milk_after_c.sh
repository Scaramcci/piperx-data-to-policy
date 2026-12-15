#!/usr/bin/env bash
# One bounded follow-up in the same allocation. No controller or network access.
set -euo pipefail
umask 077
P=$PWD
id=${PIPERX_RUN_ID:?missing run ID}
deadline=${PIPERX_DEADLINE:?missing allocation deadline}
S=${P%/*}/pi05-shared
J=$P/outputs/P5-03/$id
Q=$P/outputs/P5-02/$id
M=$P/checkpoints/pi05_base-22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0
D=$P/data/collection/milk_pi05_v1
T=$S/openpi-cache/big_vision/paligemma_tokenizer.model
C=${PIPERX_CACHE:?missing frame cache}
SUB=$J/outputs/P7-01/$id/A
A=$P/checkpoints/A_$id
config=$J/configs/experiments/milk_v1.json
source "$S/activate.sh" piper-lerobot
source "$P/.envs/lerobot-cu128-t28/bin/activate"
export CUDA_VISIBLE_DEVICES=0 OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
unset PYTHONOPTIMIZE
exec 8>"$J/queue.lock"
flock -n 8 || exit 73
phase() { date -u "+%FT%TZ $1" | tee -a "$J/status.log"; }
trap 'rc=$?; phase "exit=$rc"' EXIT
remaining() { echo $((deadline-$(date +%s))); }
run() {
    local seconds
    seconds=$(remaining)
    (( seconds > 300 )) || return 75
    timeout --kill-after=30s "${seconds}s" python -Bu "$@"
}
common=(--data "$D" --base "$M" --cache "$C" --tokenizer "$T")
verify() {
    local group=$1 logs=$2 source=$3
    shift 3
    run "$J/scripts/verify_milk_run.py" "${common[@]}" --config "$config" --group "$group" \
        --logs "$logs" --run "$P/checkpoints/${group}_$id" --source "$source" \
        --report "$J/verified_$group.json" "$@" >>"$J/verify_$group.log" 2>&1
}
train() {
    local name=$1
    shift
    phase "$name"
    run "$J/scripts/train_milk_pi05.py" "${common[@]}" --deadline "$deadline" --subset "$SUB" \
        --steps 6000 --batch 16 --seed 20261215 --lr 0.000025 "$@" >>"$J/$name.log" 2>&1
}
phase waiting_for_C
exec 9<"$Q/gpu.lock"
(( $(remaining) > 300 )) || exit 75
flock -w "$(remaining)" 9
# C records its exit while holding this same lock. Refuse partial or failed runs.
test "$(tail -1 "$Q/status.log" | awk '{print $NF}')" = launcher_exit=0
test -s "$P/checkpoints/C_$id/finished.json"
(cd "$J" && sha256sum --quiet -c frozen.sha256)
phase checking_C
verify C "$Q" "$Q"
phase C_pass
if [[ ! -s "$A/finished.json" ]]; then
    if [[ ! -s "$J/probe/probe.json" ]]; then
        (( $(remaining) > 19000 )) || exit 75
        train probe --mode probe --out "$J/probe"
    fi
    python - "$J" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
probe = json.loads((root/"probe/probe.json").read_text())
ref = json.loads((root/"inputs_A.json").read_text())
if (probe["cache"] != ref["cache"] or probe["chosen"]["batch"] != 4
        or probe["restored_max_error"] > 1e-5 or ref["starts"] != 96000 or ref["windows"] != 183):
    raise SystemExit("A probe or data checks differ from frozen settings")
PY
    if [[ ! -s "$A/latest.json" ]]; then
        train cold_start --mode train --out "$A" --probe "$J/probe/probe.json" --pause-at-ten
    fi
    train resume --mode train --out "$A" --probe "$J/probe/probe.json" --resume
fi
phase checking_A
verify A "$J" "$J/scripts" --subset "$SUB"
phase A_pass
