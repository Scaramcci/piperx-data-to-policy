#!/usr/bin/env bash
# Non-motion checks or one lab session. Only --live may start following.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
unset PYTHONPATH
export HF_HUB_OFFLINE=1
python_bin=../.venv-piperx/bin/python
mode=${1:-all}
if (( $# )); then shift; fi
usage() {
    echo '用法：bash scripts/record_boxes.sh {ports|check|follow --live|all|red|yellow|blue|y|r|b|retake} [--live] [--rounds 5|10|15] [--start-at N]' >&2
    echo '预览：bash scripts/record_boxes.sh plan [--rounds 5|10|15] [--start-at N]' >&2
    exit 2
}
case "$mode" in
  ports|check) (( $# == 0 )) || usage ;;
  follow) [[ $# == 1 && $1 == --live ]] || usage ;;
  plan|all|red|yellow|blue|y|r|b|retake) ;;
  *) usage ;;
esac

# A USB port or Linux interface name may change between sessions.
find_adapter() {
    local serial="$1" path found=""
    for path in /sys/class/net/*; do
        [[ -r "$path/device/../serial" && $(<"$path/type") == 280 ]] || continue
        [[ $(<"$path/device/../serial") == "$serial" ]] || continue
        if [[ -n "$found" ]]; then echo '适配器序列号重复。' >&2; return 1; fi
        found=${path##*/}
    done
    [[ -n "$found" ]] || { echo '未找到登记的 CAN 适配器，请检查连接。' >&2; return 1; }
    printf '%s\n' "$found"
}

options=()
if [[ ( $mode =~ ^[yrb]$ || $mode == retake ) && ${1:-} != --live ]]; then
    options+=(--preview)
fi
if [[ $mode == plan ]]; then
    mode=all
    options+=(--preview)
    [[ ${1:-} != --live ]] || usage
fi
if [[ $mode == ports || $mode == check || ${1:-} == --live ]]; then
    source configs/.env.boxes
    master=$(find_adapter "$MASTER_SERIAL")
    slave=$(find_adapter "$SLAVE_SERIAL")
    [[ "$master" != "$slave" ]] || { echo '主从接口冲突。' >&2; exit 1; }
    echo "按适配器序列号匹配：主臂 $master，从臂 $slave。请确认两端接线未对调。"
    for device in "$master" "$slave"; do
        state=$(<"/sys/class/net/$device/operstate")
        echo "$device $state"
        if [[ $mode == ports ]]; then
            if [[ $state == down ]]; then echo "sudo ip link set $device up type can bitrate 1000000"; fi
            continue
        fi
        if [[ $state != up ]] || ! ip -details link show dev "$device" | grep -Eq '(^|[[:space:]])bitrate 1000000([[:space:]]|$)'; then
            echo "$device 未启用或波特率未核实，请先检查 CAN。" >&2
            exit 1
        fi
    done
    if [[ $mode == ports ]]; then exit 0; fi
    if pgrep -f '(^|/| )(piper_native_master_slave|piper_master_slave_collect|piper_master_slave_teleop|record_manual)\.py( |$)' >/dev/null; then
        echo '已有跟随或录制程序，请勿重复启动。' >&2
        exit 1
    fi
    if [[ $mode == check ]]; then
        exec "$python_bin" -B scripts/check_boxes.py "$master" "$slave" "$WRIST_SERIAL" "$THIRD_SERIAL"
    fi
    shift
    if [[ $mode == follow ]]; then
        exec "$python_bin" -B ../Teleop_Data_Collection/example/teleop/piper_native_master_slave.py \
            --master-can "$master" --slave-can "$slave"
    fi
    options+=(--live --master-can "$master" --slave-can "$slave"
              --wrist-camera-serial "$WRIST_SERIAL" --third-camera-serial "$THIRD_SERIAL")
fi
if [[ $mode == retake && $# != 0 ]]; then usage; fi
while (( $# )); do
    (( $# >= 2 )) || usage
    case "$1" in
        --rounds) [[ ( $mode == all && $2 =~ ^(5|10|15)$ ) || ( $mode =~ ^[yrb]$ && $2 =~ ^(1|5|10|15)$ ) ]] || usage ;;
        --start-at) [[ $2 =~ ^[1-9][0-9]*$ ]] || usage ;;
        *) usage ;;
    esac
    options+=("$1" "$2")
    shift 2
done
exec "$python_bin" -B scripts/record_manual.py --color "$mode" \
    --fps 30 --dataset-name "milk_$mode" "${options[@]}"
