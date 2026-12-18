#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
unset PYTHONPATH
export HF_HUB_OFFLINE=1
if [[ $# -lt 2 || ! $1 =~ ^(test|r|b|y|custom)$ || $2 != --execute ]]; then
    echo '用法  bash scripts/pi05_run.sh test|r|b|y|custom --execute [--task "英文指令"] [--out-dir 目录] [--trial-id 编号] [--max-seconds 秒] [--action-steps 步数] [--max-inference-seconds 秒]' >&2
    exit 2
fi
source configs/.env.boxes
matches=()
for path in /sys/class/net/*; do
    [[ -r "$path/device/../serial" && $(<"$path/type") == 280 ]] || continue
    [[ $(<"$path/device/../serial") == "$SLAVE_SERIAL" ]] && matches+=("$path")
done
if (( ${#matches[@]} != 1 )) || [[ $(<"${matches[0]}/operstate") != up ]]; then
    echo '无法唯一识别已启动的从臂 CAN。' >&2
    exit 1
fi
exec ../.venv-piperx/bin/python -Bu -m scripts.pi05_run "$@" "${matches[0]##*/}" "$THIRD_SERIAL" "$WRIST_SERIAL"
