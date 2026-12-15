#!/usr/bin/env bash
# Start only on the allocated GPU node, from the PiperX project root.
set -euo pipefail
umask 077
P=$PWD
S=${P%/*}/pi05-shared
M=$P/checkpoints/pi05_base-22c30e5b34f9e7ab738b1b34fc2fc5ecfe2d28f0
C=${PIPERX_CACHE:?missing PIPERX_CACHE}
T=$S/openpi-cache/big_vision/paligemma_tokenizer.model
D=$P/data/collection/milk_pi05_v1
Q=$P/outputs/P5-02/${PIPERX_RUN_ID:?missing PIPERX_RUN_ID}
RUN=$P/checkpoints/C_${PIPERX_RUN_ID}
deadline=${PIPERX_DEADLINE:?missing UTC deadline}
source "$S/activate.sh" piper-lerobot
source "$P/.envs/lerobot-cu128-t28/bin/activate"
export CUDA_VISIBLE_DEVICES=0 OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
mkdir -p "$Q"
exec 9>"$Q/gpu.lock"
flock -n 9 || exit 73
trap 'rc=$?; echo "$(date -u +%FT%TZ) launcher_exit=$rc" >> "$Q/status.log"' EXIT
run_phase() {
    local phase="$1"
    shift
    date -u "+%FT%TZ $phase" >> "$Q/status.log"
    local remaining=$((deadline-$(date +%s)))
    (( remaining > 300 )) || return 75
    timeout --kill-after=30s "${remaining}s" python -Bu scripts/train_milk_pi05.py "$@" \
        --data "$D" --cache "$C" --base "$M" --tokenizer "$T" --deadline "$deadline" \
        --steps 6000 --batch 16 --seed 20261215 --lr 0.000025 >> "$Q/$phase.log" 2>&1
}
test -s "$C/complete.json"
test -s "$M/model.safetensors"
if [[ ! -s "$Q/probe/probe.json" ]]; then
    run_phase probe --mode probe --out "$Q/probe"
fi
if [[ ! -s "$RUN/latest.json" ]]; then
    run_phase cold_start --mode train --probe "$Q/probe/probe.json" --out "$RUN" --pause-at-ten
fi
if [[ ! -s "$RUN/finished.json" ]]; then
    run_phase resume --mode train --probe "$Q/probe/probe.json" --out "$RUN" --resume
fi
