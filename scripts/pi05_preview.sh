#!/usr/bin/env bash
# Read-only C/6000 inference. No motion or arm configuration calls.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
unset PYTHONPATH
umask 077
export HF_HUB_OFFLINE=1
py=../.venv-piperx/bin/python
usage() {
    echo '用法  bash scripts/pi05_preview.sh r|y|b|all [--replay]'
    echo '默认读取双相机和从臂反馈。--replay 使用已保存的双视角和状态。两种模式均不发动作。'
}
case "${1:-}" in
    -h|--help) usage; exit 0 ;;
    r|y|b|all) color=$1 ;;
    *) usage >&2; exit 2 ;;
esac
if (( $# > 2 )); then usage >&2; exit 2; fi
opts=(--color "$color")
case "${2:-}" in
    --replay)
        mode=replay
        opts+=(--replay outputs/P6-02/field_20261217/run1)
        devices=(unused unused unused)
        echo '使用 12 月 17 日保存的黄蓝红布局画面，不打开设备。'
        ;;
    '')
        mode=field
        source configs/.env.boxes
        matches=()
        for path in /sys/class/net/*; do
            [[ -r "$path/device/../serial" && $(<"$path/type") == 280 ]] || continue
            [[ $(<"$path/device/../serial") == "$SLAVE_SERIAL" ]] && matches+=("$path")
        done
        if (( ${#matches[@]} != 1 )); then echo '未唯一识别从臂 CAN，请核对设备。' >&2; exit 1; fi
        if [[ $(<"${matches[0]}/operstate") != up ]]; then echo '从臂 CAN 未启用。' >&2; exit 1; fi
        devices=("${matches[0]##*/}" "$THIRD_SERIAL" "$WRIST_SERIAL")
        echo "读取现场双相机和从臂 ${devices[0]} 的反馈。"
        ;;
    *) usage >&2; exit 2 ;;
esac
source configs/.env.pi05
printf -v remote_paths 'P=%q; S=%q;' "$PI05_PROJECT" "$PI05_SHARED"
out="outputs/P6-02/preview/$(date +%Y%m%d_%H%M%S_%N)_${mode}_${color}"
if [[ ${PI05_PREVIEW_RESULT:-} == 1 ]]; then echo "PI05_OUTPUT=$PWD/$out"; fi
exec timeout --foreground 540 "$py" -Bu scripts/field_c_dry.py "${opts[@]}" "$out" "${devices[@]}" \
    ssh -F /dev/null -T -o StrictHostKeyChecking=yes -o ConnectTimeout=10 \
    -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -p "$PI05_PORT" "$PI05_REMOTE" "$remote_paths"'
    set -e
    cd "$P"
    source "$S/activate.sh" piper-lerobot
    export CUDA_VISIBLE_DEVICES=0 OMP_NUM_THREADS=3 MKL_NUM_THREADS=3 OPENBLAS_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
    source "$P/.envs/lerobot-cu128-t28/bin/activate"
    exec timeout 510 python -Bu "$P/outputs/P6-01/20261217/check_c_rpc.py" serve "$P" "$S/openpi-cache/big_vision/paligemma_tokenizer.model"'
