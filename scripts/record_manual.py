#!/usr/bin/env python3
"""手动逐条录制 Piper 双路 RGB。默认模拟，实机使用同学仓库的单个 CanBridge。"""

import argparse
from contextlib import ExitStack
from datetime import datetime
import json
import math
import os
from pathlib import Path
import select
import signal
import sys
import termios
import time

PROJECT = Path(__file__).resolve().parents[1]
TELEOP = PROJECT.parent / "Teleop_Data_Collection" / "example" / "teleop"
COLORS = {"red": "红", "yellow": "黄", "blue": "蓝"}
# Left to right in the fixed view, then target order from the pilot plan.
LAYOUTS = (("红黄蓝", "红蓝黄"), ("黄蓝红", "黄红蓝"), ("蓝红黄", "蓝黄红"),
           ("蓝黄红", "红黄蓝"), ("黄红蓝", "蓝红黄"))
# Keep L01–L05 stable in old and new recordings. Block order is independent of ID.
BLOCKS = (("L06", "红蓝黄"), ("L01", "红黄蓝"), ("L03", "蓝红黄"),
          ("L04", "蓝黄红"), ("L05", "黄红蓝"), ("L02", "黄蓝红"))
POSITIONS = ("左", "中", "右")


SHORT_COLORS = {"y": "yellow", "r": "red", "b": "blue"}
SINGLE_LAYOUTS = ("红黄蓝", "蓝黄红", "红蓝黄", "蓝红黄", "黄红蓝", "黄蓝红")
SINGLE_VERSION = "single_color_six_v1"
COLLECTION = PROJECT / "data/collection/milk_v1"


def single_plan(color, rounds):
    ids = {layout: key for key, layout in BLOCKS}
    plan = []
    for block, layout in enumerate(SINGLE_LAYOUTS, 1):
        position = POSITIONS[layout.index(COLORS[color])]
        for rep in range(1, rounds + 1):
            plan.append(dict(slot=len(plan) + 1, color=color, planned_layout=ids[layout],
                             left_to_right=layout, block=block, round_in_layout=rep,
                             target_position=position, color_number=len(plan) + 1,
                             task=f"Pick up the {color} milk carton and place it in the tray."))
    return plan


RETAKE_CONFIG = PROJECT / "configs/retakes_20261214.json"


def retake_plan():
    config = json.loads(RETAKE_CONFIG.read_text(encoding="utf-8"))
    plan = []
    ids = set()
    for block, group in enumerate(config["groups"], 1):
        color = group["color"]
        original = single_plan(color, 10)
        for rep, number in enumerate(group["slots"], 1):
            key = f"{color}-{number:02d}"
            if key in ids or not 1 <= number <= len(original):
                raise ValueError(f"补录计划号重复或越界 {key}")
            ids.add(key)
            row = original[number - 1]
            if row["left_to_right"] != group["layout"]:
                raise ValueError(f"补录布局不匹配 {key}")
            # Original slot is a quota ID, never overwrite that source episode.
            row.update(slot=len(plan)+1, retake_id=key, original_slot=number,
                       retake_reason=group["reason"], optional=group.get("optional", False),
                       block=block, group_step=rep, group_size=len(group["slots"]))
            plan.append(row)
    return config["version"], plan


def retake_remaining(plan, folder, version):
    saved = set()
    for path in folder.glob("*/meta/piper_capture.json"):
        meta = json.loads(path.read_text(encoding="utf-8"))
        if meta.get("plan_version") != version or meta.get("synthetic") is not False:
            continue
        if not meta.get("finished_at") or meta.get("finalize_error"):
            print(f"未正常封存，暂不计数 {path.parent.parent}", flush=True)
            continue
        for row in meta["episodes"]:
            if (row.get("outcome") in ("success", "pending_review")
                    and row.get("quality_status") != "excluded" and row["frames"] > 0):
                saved.add((row["retake_id"], row["color"], row["left_to_right"], row["task"]))
    return [s for s in plan if (s["retake_id"], s["color"], s["left_to_right"], s["task"]) not in saved]


def retake_hint(slot, previous=None):
    notice = []
    if previous is None or slot["left_to_right"] != previous["left_to_right"]:
        notice.append("【核对布局】" if previous is None else "【更换布局】")
    if previous and slot["color"] != previous["color"]:
        notice.append("【换目标颜色】")
    if slot["optional"]:
        notice.append("【可选优化，可在等待时 Ctrl+C 封存】")
    layout = "  ".join(slot["left_to_right"])
    return (f"{''.join(notice)}固定画面从左到右  {layout}  | "
            f"抓【{slot['target_position']} · {COLORS[slot['color']]}色】  "
            f"本组 {slot['group_step']}/{slot['group_size']}")


def prepare_retakes(args):
    args.retake_version, plan = retake_plan()
    todo = retake_remaining(plan, args.save_path, args.retake_version)
    required = sum(not s["optional"] for s in todo)
    print(f"补录目录 {args.save_path}\n还需补录 {required} 条，另有 {len(todo)-required} 条可选优化。"
          "按已封存条目续录，合格数另计。", flush=True)
    if not todo:
        print("补录清单已完成，不启动设备。")
        return plan, todo
    args.start_at = todo[0]["slot"]
    if args.preview:
        previous = None
        for s in todo:
            print(f"第 {s['slot']:02d} 条  {retake_hint(s, previous)}")
            previous = s
    else:
        print(f"下一条是补录第 {args.start_at} 条。{retake_hint(todo[0])}", flush=True)
    return plan, todo


def slot_key(row):
    # Stable even when increasing from 10 to 15 per layout.
    return row["planned_layout"], row["round_in_layout"]


def remaining_slots(plan, directory, color):
    saved = set()
    for path in directory.glob("*/meta/piper_capture.json"):
        meta = json.loads(path.read_text(encoding="utf-8"))
        if (meta.get("plan_version") != SINGLE_VERSION or meta.get("synthetic") is not False
                or meta.get("color") != color):
            continue
        if not meta.get("finished_at") or meta.get("finalize_error"):
            print(f"未正常封存，暂不计数 {path.parent.parent}", flush=True)
            continue
        for row in meta["episodes"]:
            if (row["color"] == color and row["frames"] > 0 and
                    row.get("outcome") not in ("failure", "aborted") and
                    row.get("quality_status") != "excluded"):
                saved.add(slot_key(row))
    return [row for row in plan if slot_key(row) not in saved]


def single_hint(slot, rounds, changed):
    notice = "【更换布局】" if changed else ""
    return (f"{notice}布局 {slot['block']}/6  从左到右 {slot['left_to_right']}  "
            f"抓【{slot['target_position']} · {COLORS[slot['color']]}色】  "
            f"本组 {slot['round_in_layout']}/{rounds}")


def layout_plan(rounds):
    names = {word: name for name, word in COLORS.items()}
    plan = []
    for block, (layout_id, layout) in enumerate(BLOCKS, 1):
        for cycle in range(1, rounds + 1):
            for position, word in zip(POSITIONS, layout, strict=True):
                name = names[word]
                plan.append(dict(slot=len(plan) + 1, color=name, planned_layout=layout_id,
                                 left_to_right=layout, block=block, round_in_layout=cycle,
                                 target_position=position, color_number=(block - 1) * rounds + cycle,
                                 task=f"Pick up the {name} milk carton and place it in the tray."))
    return plan


def layout_hint(slot, rounds, first=False):
    notice = ""
    if first:
        notice = "请核对摆放。"
    elif slot["round_in_layout"] == 1 and slot["target_position"] == "左":
        notice = "【更换布局】请按新顺序摆放。"
    return (f"{notice}布局 {slot['block']}/{len(BLOCKS)}，固定画面从左到右 {slot['left_to_right']}，"
            f"第 {slot['round_in_layout']}/{rounds} 轮，抓【{slot['target_position']} · "
            f"{COLORS[slot['color']]}色】。开始前确认三盒归位、托盘为空。")


def color_plan(color, per_color):
    names = {word: name for name, word in COLORS.items()}
    plan = []
    for group in range(per_color):
        index = group % len(LAYOUTS)
        layout, targets = LAYOUTS[index]
        for word in targets:
            name = names[word]
            if color in ("all", name):
                plan.append(dict(slot=len(plan) + 1, color=name, planned_layout=f"L{index+1:02}",
                                 left_to_right=layout, color_number=group + 1,
                                 task=f"Pick up the {name} milk carton and place it in the tray."))
    return plan


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true",
                        help="实机模式，进入等待前即使能并跟随，需先确认姿态、机位和现场停止条件")
    parser.add_argument("--master-can", default="can0")
    parser.add_argument("--slave-can", default="can1")
    parser.add_argument("--firmware", default="v189", choices=["default", "v183", "v188", "v189"])
    parser.add_argument("--wrist-camera-serial")
    parser.add_argument("--third-camera-serial")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--task", help="自定义固定指令")
    mode.add_argument("--color", choices=["all", "retake", *COLORS, *SHORT_COLORS], help="三色轮换或只录一种颜色")
    size = parser.add_mutually_exclusive_group()
    size.add_argument("--per-color", type=int, help="旧版五布局计划，单色默认 20")
    size.add_argument("--rounds", type=int, choices=(1, 5, 10, 15), help="六布局计划，每种布局的轮数，默认 10")
    parser.add_argument("--preview", action="store_true", help="打印六布局计划后退出，不连接设备")
    parser.add_argument("--start-at", type=int, help="从第几个计划席位开始，新建目录")
    parser.add_argument("--dataset-name", default="piper_manual")
    parser.add_argument("--save-path", type=Path)
    parser.add_argument("--episode-seconds", type=float,
                        help="显式指定时使用原定时模式，省略时按回车结束并保存")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--num-episodes", type=int, help="可选的条数上限，默认按 Ctrl+C 结束")
    parser.add_argument("--no-voice", action="store_true")
    args = parser.parse_args(argv)
    if (args.fps < 1 or (args.episode_seconds is not None and
            (not math.isfinite(args.episode_seconds) or round(args.episode_seconds * args.fps) < 1))
            or (args.num_episodes is not None and args.num_episodes < 1)):
        parser.error("帧率、每条帧数和条数上限必须为正")
    args.retake = args.color == "retake"
    if args.retake and (any(x is not None for x in (args.start_at, args.per_color, args.rounds,
                                                    args.num_episodes, args.episode_seconds))
                        or (args.preview and args.live) or (args.live and args.save_path is not None)):
        parser.error("补录使用固定清单、保存位置和手动回车，预览不启动设备")
    args.single = args.color in SHORT_COLORS
    args.auto_resume = args.single and args.start_at is None
    if args.start_at is None:
        args.start_at = 1
    if args.retake:
        args.auto_resume = True
        args.dataset_name = "milk_retake"
        if args.live or args.preview:
            args.save_path = COLLECTION / "补录"
    elif args.single:
        if args.per_color is not None or args.num_episodes is not None or (args.preview and args.live):
            parser.error("单色分组请使用 --rounds，预览不能同时启动实机")
        args.color = SHORT_COLORS[args.color]
        args.rounds = args.rounds or 10
        args.per_color = len(SINGLE_LAYOUTS) * args.rounds
        if not 1 <= args.start_at <= args.per_color:
            parser.error("--start-at 超出单色计划范围")
        args.dataset_name = "milk_" + args.color
        if args.save_path is None and (args.live or args.preview):
            args.save_path = COLLECTION / args.color
    elif args.rounds is not None or args.preview or (args.color == "all" and args.per_color is None):
        if args.rounds == 1 or args.color != "all" or args.per_color is not None or args.num_episodes is not None:
            parser.error("分布局录制请使用 --color all，勿同时指定旧版条数")
        if args.preview and args.live:
            parser.error("预览不可使用 --live")
        args.rounds = args.rounds or 10
        args.per_color = len(BLOCKS) * args.rounds
        if not 1 <= args.start_at <= args.per_color * len(COLORS):
            parser.error("--start-at 超出本次分布局计划范围")
    elif args.color:
        if args.per_color is None:
            args.per_color = 20
        if args.per_color < 1 or args.num_episodes is not None:
            parser.error("颜色模式请用正整数 --per-color，不与 --num-episodes 混用")
        if not 1 <= args.start_at <= args.per_color * (3 if args.color == "all" else 1):
            parser.error("--start-at 超出计划范围")
    elif args.per_color is not None or args.start_at != 1:
        parser.error("--per-color 和 --start-at 需要指定 --color")
    if not args.dataset_name or Path(args.dataset_name).name != args.dataset_name:
        parser.error("请用 --save-path 指定父目录")
    if args.live:
        if not args.color and (not args.task or not args.task.strip()):
            parser.error("实机必须指定 --task 或 --color")
        if args.master_can == args.slave_can:
            parser.error("主从 CAN 不可相同")
        if not args.wrist_camera_serial or not args.third_camera_serial or args.wrist_camera_serial == args.third_camera_serial:
            parser.error("请分别指定腕部和固定相机的序列号")
    else:
        if not args.color:
            args.task = "SYNTHETIC - " + (args.task or "manual test")
        args.dataset_name = "synthetic_" + args.dataset_name
    if args.save_path is None:
        args.save_path = PROJECT / ("data/trials" if args.live else "outputs/manual_sim")
    return args


class Session:
    """Handle SIGINT cooperatively so it cannot split a Parquet/video commit."""
    def __init__(self):
        self.bridge = None
        self.stopping = False
        self.failure_reason = None
        self.allow_failure = False

    def interrupt(self, *_):
        if self.stopping:
            return
        self.stopping = True
        if self.bridge is not None:
            self.bridge.stop_event.set()

    def check(self):
        if self.stopping:
            raise KeyboardInterrupt
        if self.bridge is not None and self.bridge.error is not None:
            raise RuntimeError(f"CAN 转发异常，结束本批录制：{self.bridge.error}")

    def wait_until(self, deadline):
        while True:
            self.check()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.05, remaining))

    def enter_pressed(self, timeout=0):
        self.check()
        if not select.select([sys.stdin], [], [], timeout)[0]:
            return False
        # Use the terminal's canonical line discipline without TextIO read-ahead.
        line = os.read(sys.stdin.fileno(), 4096)
        if not line:
            self.interrupt()
        self.check()
        if self.allow_failure and (line == b"f\n" or line.startswith(b"f ")):
            self.failure_reason = line[1:].decode("utf-8", errors="replace").strip() or "operator_marked"
            return True
        return line == b"\n"

    def wait_enter(self, index, hint):
        self.check()
        # Discard extra keys queued while saving. Never auto-start on a double tap.
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
        print(f"未录制 | {hint}\n等待第 {index} 条，按回车开始，Ctrl+C 结束整批。", flush=True)
        while not self.enter_pressed(0.1):
            pass

    def next_frame(self, deadline, manual):
        if not manual:
            self.wait_until(deadline)
            return True
        while True:
            remaining = deadline - time.monotonic()
            if self.enter_pressed(max(0, min(0.05, remaining))):
                return False
            if remaining <= 0:
                return True


def live_source(c, args, session, resources):
    wrist, third, _ = c.select_camera_serials(args.wrist_camera_serial, args.third_camera_serial)
    fk = c.PiperForwardKinematics(c.DEFAULT_URDF, "link6")
    cameras = []
    for sn in (wrist, third):
        cam = c.D455Camera(sn, 640, 480, args.fps)
        resources.callback(cam.stop)
        cameras.append(cam)

    print("即将启用跟随，等待和复位时也会跟随。请勿同时运行独立跟随程序。", flush=True)
    session.check()
    master = c.connect_arm(args.master_can, args.firmware)
    resources.callback(master.disconnect)
    session.check()
    slave = c.connect_arm(args.slave_can, args.firmware)
    resources.callback(slave.disconnect)
    gripper = slave.init_effector(slave.OPTIONS.EFFECTOR.AGX_GRIPPER)
    session.check()
    slave.set_follower_mode()
    session.check()
    slave.enable()
    session.wait_until(time.monotonic() + 0.2)
    master.set_leader_mode()
    session.check()
    master.restore_leader_drag_mode()
    leader = c.MasterAction()
    bridge = c.CanBridge(args.master_can, args.slave_can, leader)
    session.bridge = bridge
    session.check()
    bridge.start()
    resources.callback(bridge.stop)
    if not bridge.ready_event.wait(timeout=2):
        raise RuntimeError("CAN 转发未就绪")
    print("跟随已启动，正在等待主臂目标。", flush=True)
    while leader.snapshot()[0] is None:
        session.wait_until(time.monotonic() + 0.05)

    def read_frame(_):
        w, _, tw = cameras[0].get()
        t, _, tt = cameras[1].get()
        target, ta = leader.snapshot()
        state, pose, ts = c.read_follower_state(slave, gripper)
        return w, t, target, state, fk.pose(target[:6]), pose, (tw, tt, ta, ts)
    return read_frame


def synthetic_frame(i):
    import numpy as np
    image = np.full((48, 64, 3), i % 200, dtype=np.uint8)
    state = np.full(7, i * 0.001, dtype=np.float32)
    pose = state[:6].copy()
    return image, 255 - image, state, state, pose, pose, (time.time_ns(),) * 4


def prepare_plan(args):
    if args.retake:
        return prepare_retakes(args)
    if not args.single:
        plan = layout_plan(args.rounds) if args.rounds else (
            color_plan(args.color, args.per_color) if args.color else [])
        return plan, plan[args.start_at-1:]
    plan = single_plan(args.color, args.rounds)
    todo = (remaining_slots(plan, args.save_path.expanduser(), args.color)
            if args.auto_resume else plan[args.start_at-1:])
    print(f"本次只抓【{COLORS[args.color]}色】。每组 {args.rounds} 条，计划 {len(plan)} 条。"
          f"本次待录 {len(todo)} 条，按保存数统计，合格数另计。", flush=True)
    if not args.auto_resume:
        print("手动指定起点，本次不跳过已保存条目。", flush=True)
    if todo:
        args.start_at = todo[0]["slot"]
        print(f"下一条是第 {args.start_at} 条。{single_hint(todo[0], args.rounds, False)}", flush=True)
    else:
        print("该颜色计划已存满，不启动设备。")
    return plan, todo


def record(args, session, c, dataset_class, plan, todo):
    import numpy as np
    width, height = (640, 480) if args.live else (64, 48)
    name = args.dataset_name + datetime.now().strftime("_%Y%m%d-%H-%M-%S-%f")
    root = args.save_path.expanduser().resolve() / name
    frames = round(args.episode_seconds * args.fps) if args.episode_seconds is not None else None
    if plan and not args.live:
        for slot in plan:
            slot["task"] = "SYNTHETIC - " + slot["task"]
    print(f"保存目录 {root}", flush=True)
    if args.single or args.retake:
        print("每条开始前三盒归位、托盘为空。复位期间不录制，实机仍在跟随。", flush=True)
        if frames is None:
            print("失败时可输入 f 加空格和原因，回车保存失败记录，下一条重试。", flush=True)
    elif args.rounds:
        print(f"每种布局 {args.rounds} 轮，共 {len(plan)} 条。每轮按左、中、右各录一条。"
              "每条单独保存，复位期间不录制。", flush=True)
    print("回车开始，再按回车结束并保存。" if frames is None else f"定时录制，每条 {frames} 帧。", flush=True)
    dataset = dataset_class.create(
        repo_id=f"local/{name}", root=root, fps=args.fps, features=c.dataset_features(width, height),
        robot_type="piper_master_slave", use_videos=True, video_backend="pyav",
        batch_encoding_size=1, vcodec="libsvtav1", streaming_encoding=True,
        encoder_queue_maxsize=120, encoder_threads=2,
    )
    meta = dict(format="lerobot_v3_piper_master_slave_v1", synthetic=not args.live,
                training_use="analysis_only", start_mode="manual_enter", task=args.task,
                stop_mode="enter" if frames is None else "timer", episodes=[],
                color=args.color, per_color=args.per_color, start_at=args.start_at,
                saved_by_color={key: 0 for key in COLORS if args.color in ("all", "retake", key)},
                fps=args.fps, episode_seconds=args.episode_seconds, completed_episodes=0,
                master_can=args.master_can, slave_can=args.slave_can, firmware=args.firmware,
                camera_serials=dict(wrist=args.wrist_camera_serial, third=args.third_camera_serial),
                action_semantics="leader vs follower EEF delta, leader gripper width",
                action_joint_absolute_semantics="leader joints and gripper, not confirmed TX")
    if args.retake:
        meta.update(plan_version=args.retake_version, auto_resume=True, next_slot=args.start_at,
                    planned_episodes=len(plan), planned_slots=[s["retake_id"] for s in plan])
    elif args.single:
        meta.update(plan_version=SINGLE_VERSION, rounds_per_layout=args.rounds,
                    planned_episodes=len(plan), layout_order=[s["planned_layout"] for s in plan
                                                              if s["round_in_layout"] == 1],
                    auto_resume=args.auto_resume, next_slot=args.start_at)
    elif args.rounds:
        meta.update(plan_version="six_layouts_ltr_v1", rounds_per_layout=args.rounds,
                    planned_episodes=len(plan), layout_order=[key for key, _ in BLOCKS],
                    next_slot=args.start_at)
    sidecar = root / "meta/piper_capture.json"

    def update():
        tmp = sidecar.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(sidecar)

    phase = "setup"
    try:
        c.configure_streaming_video_encoder(dataset, gop=2, preset=12)
        dataset.meta.update_chunk_settings(video_files_size_in_mb=100000, data_files_size_in_mb=100000)
        update()
        with ExitStack() as resources:
            observer = None
            if (args.single or args.retake) and args.live:
                from tx_observer import TxObserver
                observer = TxObserver(c.can, args.slave_can, c.PIPER_LEADER_CONTROL_IDS)
                resources.callback(observer.close)
            read = live_source(c, args, session, resources) if args.live else synthetic_frame
            while args.num_episodes is None or meta["completed_episodes"] < args.num_episodes:
                done = meta["completed_episodes"]
                if plan and done >= len(todo):
                    phase = "quota_reached"
                    print("计划已录完，已停止录制。按 Ctrl+C 封存并退出。", flush=True)
                    while True:
                        session.enter_pressed(0.2)
                slot = todo[done] if plan else {"slot": args.start_at + done, "task": args.task}
                number = slot["slot"]
                hint = slot["task"]
                changed = done > 0 and args.single and slot["block"] != todo[done - 1]["block"]
                if args.retake:
                    previous = todo[done-1] if done else None
                    hint = retake_hint(slot, previous) + f"  补录 {number}/{len(plan)}"
                elif args.single:
                    hint = single_hint(slot, args.rounds, changed) + f"  计划 {number}/{len(plan)}"
                elif args.rounds:
                    hint = layout_hint(slot, args.rounds, first=number == args.start_at)
                    hint += f" 计划 {number}/{len(plan)}"
                elif plan:
                    hint = (f"{slot['planned_layout']} 固定视角从左到右 {slot['left_to_right']}，"
                            f"抓【{COLORS[slot['color']]}色】第 {slot['color_number']}/{args.per_color} 条，"
                            f"计划 {number}/{len(plan)}")
                phase = "waiting"
                if args.live and not args.no_voice and args.retake:
                    cue = "Check layout. " if not previous or previous["left_to_right"] != slot["left_to_right"] else ""
                    c.speak(cue + f"Pick {slot['color']}.", True)
                elif args.live and not args.no_voice and args.single:
                    if done == 0:
                        c.speak(f"Only pick {args.color}.", True)
                    elif changed:
                        c.speak("Change layout.", True)
                elif args.live and not args.no_voice and plan:
                    cue = f"Next target: {slot['color']}"
                    if args.rounds and (number == args.start_at or
                                        (slot["round_in_layout"] == 1 and slot["target_position"] == "左")):
                        cue = "Check layout. " + cue
                    c.speak(cue, True)
                session.wait_enter(number, hint)
                if frames is not None:
                    c.speak(f"Start recording episode {number}", args.live and not args.no_voice)
                session.check()
                phase = "recording"
                # Drop frames already queued during a potentially long manual wait.
                if args.live:
                    read(0)
                session.check()
                if frames is None:
                    target_hint = f"【{slot['target_position']} · {COLORS[slot['color']]}色】" if args.rounds or args.retake else ""
                    print(f"正在录制第 {number} 条{target_hint}，按回车结束并保存。", flush=True)
                session.allow_failure = (args.single or args.retake) and frames is None
                session.failure_reason = None
                frame_times = []
                grip_widths = []
                if observer:
                    observer.begin()
                start = time.monotonic()
                i = 0
                while frames is None or i < frames:
                    if not session.next_frame(start + i / args.fps, frames is None):
                        break
                    wrist, third, target, state, goal, pose, times = read(i)
                    session.check()
                    if frames is None and session.enter_pressed():
                        break
                    dataset.add_frame({
                        "observation.state": state, "observation.eef_pose": pose,
                        "observation.leader_state": target.astype(np.float32),
                        "observation.leader_eef_pose": goal,
                        "action": c.relative_eef_action(pose, goal, float(target[6])),
                        "action.joint_absolute": target.astype(np.float32),
                        "observation.images.wrist": wrist, "observation.images.third": third,
                        **{f"timestamp.{key}_ns": np.asarray([ts], dtype=np.int64)
                           for key, ts in zip(("cam_wrist", "cam_third", "action", "state"), times, strict=True)},
                        "task": slot["task"],
                    })
                    if observer:
                        frame_times.append(times)
                        if args.retake:
                            grip_widths.append(float(state[6]))
                    i += 1
                session.allow_failure = False
                if not i:
                    print("尚无完整帧，请重新开始本条。", flush=True)
                    continue
                phase = "saving"
                print(f"正在保存第 {number} 条…", flush=True)
                row = dict(slot, episode_index=done, frames=i, outcome="pending_review")
                if observer:
                    echo = observer.finish(root, done, frame_times)
                    row["tx_observation"] = echo
                    if echo["error"] or echo["first_frame_with_all_ids"] is None:
                        print("本条未完整观察到从臂接口的发送回显，需单独检查。", flush=True)
                    if args.retake and not session.failure_reason:
                        if i < args.fps:
                            session.failure_reason = "不足一秒，疑似误触"
                        elif echo["error"] or echo["first_frame_with_all_ids"] is None:
                            session.failure_reason = "发送回显缺失"
                        elif max(grip_widths) - min(grip_widths) < 0.001:
                            session.failure_reason = "夹爪开度变化不足 1 毫米"
                if session.failure_reason:
                    row.update(outcome="failure", failure_reason=session.failure_reason,
                               quality_status="excluded")
                    todo.insert(done + 1, slot)
                dataset.save_episode()
                meta["episodes"].append(row)
                meta["completed_episodes"] += 1
                if plan:
                    meta["saved_by_color"][slot["color"]] += 1
                if args.rounds or args.retake:
                    meta["next_slot"] = todo[done + 1]["slot"] if done + 1 < len(todo) else None
                update()
                print(f"第 {number} 条已保存，{i} 帧。", flush=True)
                if session.failure_reason:
                    print(f"已标记失败（{session.failure_reason}），不计入配额。复位后重试第 {number} 条。", flush=True)
                if session.stopping:
                    break
                if not plan:
                    c.speak(f"End recording episode {number}", args.live and not args.no_voice)
            phase = "finished"
    except KeyboardInterrupt:
        session.stopping = True
        if phase == "recording":
            meta["aborted_episode"] = dict(slot, number=number, reason="interrupted",
                                           frames=dataset.episode_buffer["size"])
            print("已中止当前未完成回合。", flush=True)
            dataset.clear_episode_buffer(delete_images=True)
    except Exception as exc:
        meta["error"] = str(exc)
        if phase in ("recording", "saving"):
            meta["aborted_episode"] = dict(slot, reason=str(exc), phase=phase)
        raise
    finally:
        # ExitStack stops the CAN bridge before any potentially slow finalization.
        meta.update(interrupted=session.stopping, exit_phase=phase, finished_at=datetime.now().isoformat())
        try:
            dataset.finalize()
        except Exception as exc:
            meta["finalize_error"] = str(exc)
            raise
        finally:
            update()
    print(f"已封存 {meta['completed_episodes']} 条。{root}", flush=True)
    if args.retake and meta["next_slot"] is not None:
        print(f"下次运行相同补录命令，继续第 {meta['next_slot']} 条。")
    elif args.single and meta["next_slot"] is not None:
        print(f"再次运行相同颜色和轮数的命令自动续录，下一条计划号 {meta['next_slot']}。")
    elif args.rounds and meta["next_slot"] is not None:
        print(f"本计划下次续录参数  --rounds {args.rounds} --start-at {meta['next_slot']}")
    if args.live:
        print("录制结束。退出程序不会使机械臂失能，请按现场规程确认设备状态。")


def main():
    args = parse_args()
    plan, todo = prepare_plan(args)
    if args.retake and (args.preview or not todo):
        return
    if args.single and args.preview:
        print(f"正式保存目录 {args.save_path}")
        for block, layout in enumerate(SINGLE_LAYOUTS, 1):
            first = (block - 1) * args.rounds
            pending = sum(s["block"] == block for s in todo)
            print(f"第 {first + 1}–{first + args.rounds} 条  {layout}  "
                  f"抓{plan[first]['target_position']}  待录 {pending}")
        return
    if args.single and not todo:
        return
    if args.preview:
        print(f"每布局 {args.rounds} 轮，每色 {args.per_color} 条，共 {len(plan)} 条。每轮从左到右，逐盒保存并复位。")
        for i, (_, layout) in enumerate(BLOCKS):
            start = i * args.rounds * 3
            print(f"布局 {i + 1}  第 {start + 1}–{start + args.rounds * 3} 条  {layout}")
        print(layout_hint(plan[args.start_at - 1], args.rounds, first=True))
        return
    if not sys.stdin.isatty():
        raise SystemExit("请在交互式终端运行。")
    sys.path.insert(0, str(TELEOP))
    import piper_master_slave_collect as collector
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    session = Session()
    previous = signal.signal(signal.SIGINT, session.interrupt)
    try:
        record(args, session, collector, LeRobotDataset, plan, todo)
    finally:
        signal.signal(signal.SIGINT, previous)


if __name__ == "__main__":
    main()
