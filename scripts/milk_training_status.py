"""Print a read-only progress summary on the PiperX GPU host."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import time


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def stamp(when):
    return datetime.fromtimestamp(when, timezone(timedelta(hours=8))).strftime("%m-%d %H:%M:%S")


def inspect(project, run_id, group="C"):
    folder = project / "checkpoints" / f"{group}_{run_id}"
    logdir = project / ("outputs/P5-02" if group == "C" else "outputs/P5-03") / run_id
    status = logdir / "status.log"
    if not status.exists():
        raise SystemExit(f"未找到运行记录 {status}")
    line = status.read_text().strip().splitlines()[-1]
    phase = line.split()[-1]
    print(group, "组", line, "(UTC)")
    if phase == "waiting_for_C":
        print("正在等待 C 组结束并通过离线检查。")
    if phase.startswith("exit=") and phase != "exit=0":
        print("后续任务已停止，请检查", logdir / "launcher.log", "及对应阶段日志。")
    finished = read(folder / "finished.json")
    if finished:
        print("训练完成", finished["step"], stamp(finished["ended"]), "北京时间")
    elif phase.startswith(("launcher_exit=", "exit=")):
        print("启动器已退出，尚无完成标记。请检查阶段日志。")
    else:
        pid = int((logdir / "launcher.pid").read_text().strip())
        cmdline = Path(f"/proc/{pid}/cmdline")
        script = b"run_milk_c.sh" if group == "C" else b"run_milk_after_c.sh"
        if not cmdline.exists() or script not in cmdline.read_bytes():
            print("未观察到当前启动器，以下为最后的记录。")
    probe = read(logdir / "probe/probe.json")
    if probe:
        print("短跑微批", probe["chosen"]["batch"], "重载最大误差", probe["restored_max_error"])
    progress = folder / "progress.json"
    result = read(progress)
    if result:
        print("最近更新", stamp(progress.stat().st_mtime), "北京时间")
        print(f"进度 {result['step']}/{result['steps']}  loss {result['loss']:.5f}  平均 {result['average']:.2f} 秒/步")
        if (not finished and phase == "resume" and time.time()-progress.stat().st_mtime < 180
                and result["step"] >= 20):
            eta = progress.stat().st_mtime + (result["steps"] - result["step"]) * result["average"]
            print("按当前吞吐预计结束", stamp(eta), "北京时间，另计保存时间")
    latest = read(folder / "latest.json")
    if latest:
        print("最近完整断点", folder / latest["folder"])
    print("阶段日志", logdir)


def inspect_followup(project, run_id):
    logs = project / "outputs/P5-04" / run_id
    status = logs / "bd.status"
    if not status.exists():
        return
    lines = status.read_text().strip().splitlines()
    phase = lines[-1].split()[-1]
    phases = [line.split()[-1] for line in lines]
    print("B、D 接续任务", lines[-1], "(UTC)")
    if phase.startswith("exit="):
        if phase != "exit=0":
            print("接续任务已停止，请查看", logs / "bd.log")
    else:
        pid = int((logs / "bd.pid").read_text())
        try:
            active = b"run_milk_bd" in Path(f"/proc/{pid}/cmdline").read_bytes()
        except FileNotFoundError:
            active = False
        if not active:
            print("未观察到接续进程，以下为最后的记录。")
    for group in ("B", "D"):
        folder = project / "checkpoints" / f"{group}_{run_id}"
        progress = folder / "progress.json"
        result = read(progress)
        if group+"_pass" in phases:
            print(group, "组训练及离线检查通过")
        elif group not in phases:
            print(group, "组等待前序任务")
            continue
        elif not result:
            print(group, "组正在准备或试训，请查看阶段日志。")
            continue
        if result:
            step = result["step"]
            total = result.get("steps", 6000)
            avg = result["average"] if group == "B" else result["elapsed"] / step
            last = progress.stat().st_mtime
            print(f"{group} 组 {step}/{total}  loss {result['loss']:.5f}  平均 {avg:.2f} 秒/步  更新于 {stamp(last)} 北京时间")
            if phase == group and time.time()-last < 180 and 20 <= step < total:
                print("按当前吞吐预计结束", stamp(last + (total-step)*avg), "北京时间，另计保存时间")
        if group == "B":
            latest = read(folder / "latest.json")
            if latest:
                print("最近完整断点", folder / latest["folder"])
    print("接续日志", status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", nargs="?", default="20261215")
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    inspect(project, args.run_id)
    queue = project / "outputs/P5-03" / args.run_id
    if (queue / "status.log").exists():
        inspect(project, args.run_id, "A")
        for group in ("C", "A"):
            report = read(queue / f"verified_{group}.json")
            if report:
                print(group, "组离线检查", "通过" if report["passed"] else "待复核",
                      "重载误差", report["max_reload_error"], "各维超出示教范围次数", report["outside_demo_range"])
    inspect_followup(project, args.run_id)
