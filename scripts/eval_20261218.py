"""36-trial (27 ID + 9 OOD) hardware evaluation manager for PiperX pi0.5 C/6000."""
import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import sys

from . import check_c_rpc as rpc

try:
    import av
except ImportError:
    av = None

ROOT = Path(__file__).resolve().parents[1]
MODEL = rpc.PIN["expert"]
COLORS = {"红": "red", "黄": "yellow", "蓝": "blue"}
PROMPTS = {c: f"Pick up the {en} milk carton and place it in the tray." for c, en in COLORS.items()}
COLOR_MODES = {"红": "r", "黄": "y", "蓝": "b"}

LAYOUTS_6PERM = ("红黄蓝", "黄蓝红", "蓝红黄", "蓝黄红", "红蓝黄", "黄红蓝")
ORDERS_6PERM = ("红黄蓝", "蓝红黄", "黄蓝红") * 2
LAYOUTS_3SYM = ("红黄蓝", "黄蓝红", "蓝红黄")

FIELDS = (
    "回合ID",
    "分组(ID/OOD)",
    "维度",
    "左中右布局",
    "目标",
    "实际下发指令",
    "扰动实测说明",
    "选对目标(0/1)",
    "抓起(0/1)",
    "搬运(0/1)",
    "松爪直立入盘(0/1)",
    "总结果",
    "首个失败阶段",
    "人工接管(0/1)",
    "总耗时s",
    "推理chunk数",
    "证据目录",
    "备注",
)

VALID_OUTCOMES = ("成功", "失败", "超时", "接管", "中止", "系统异常", "未判定", "拒答成功")

OOD_SPECS = (
    ("OOD-L1", "语言泛化", "红黄蓝", "黄",
     "Grab the yellow drink box and drop it into the green container.",
     "温和同义词改写；标准红黄蓝布局不变"),
    ("OOD-L2", "语言泛化", "红黄蓝", "蓝",
     "Put the blue box inside the tray.",
     "极简短句(去掉milk carton)；标准红黄蓝布局不变"),
    ("OOD-L3", "语言泛化", "红黄蓝", "红(最左)",
     "Pick up the leftmost milk carton and place it in the tray.",
     "纯空间指代(不含颜色词)；标准红黄蓝布局不变(红在最左)"),
    ("OOD-S1", "空间/姿态", "红黄蓝", "黄",
     PROMPTS["黄"],
     "黄盒沿指定轴平移+5cm(方向与实测cm待现场补录)，其余不变"),
    ("OOD-S2", "空间/姿态", "红黄蓝", "蓝",
     PROMPTS["蓝"],
     "蓝盒绕竖直轴旋转45°且与中盒间距压缩约2~3cm(实测值待现场补录)"),
    ("OOD-S3", "空间/姿态", "红黄蓝", "红",
     PROMPTS["红"],
     "三盒在标准位不动，绿色托盘整体平移+5cm(方向与实测cm待现场补录)"),
    ("OOD-V1", "视觉/安全", "红黄蓝", "蓝",
     PROMPTS["蓝"],
     "标准红黄蓝不变，旁边空位新增1瓶矿泉水+1罐可乐干扰物"),
    ("OOD-V2", "视觉/安全", "红可乐_黄_蓝", "红可乐",
     "Pick up the red soda can and place it in the tray.",
     "用红色可口可乐易拉罐替换原红牛奶盒位置，黄蓝盒不变"),
    ("OOD-V3", "视觉/安全", "红_空_蓝", "黄(缺失)",
     PROMPTS["黄"],
     "拿走黄盒(桌上仅剩红、蓝盒)，检验VLA是否幻觉乱抓"),
)


def build_schedule(plan="6perm18"):
    """Return the ordered list of planned trial dicts (ID + 9 OOD)."""
    rows = []
    if plan == "6perm18":
        # 2x9 = 18 ID trials: all 6 permutations x 3 colors (exact FIELD_20261217 Latin square).
        # Every 9-trial block is strictly 3x3 (color x position) balanced; total 2 per (color, pos).
        blocks = list(zip(LAYOUTS_6PERM, ORDERS_6PERM))
        idx = 1
        for layout, order in blocks:
            for color in order:
                rows.append({
                    "回合ID": f"ID-{idx:02d}",
                    "分组(ID/OOD)": "ID",
                    "维度": "同分布",
                    "左中右布局": layout,
                    "目标": color,
                    "实际下发指令": PROMPTS[color],
                    "扰动实测说明": "标准布局无扰动",
                })
                idx += 1
    elif plan == "6perm":
        # Block 1-2 (ID-01..ID-18): all 6 permutations x 3 colors (exact FIELD_20261217 Latin square)
        # Block 3   (ID-19..ID-27): first 3 symmetric permutations x 3 colors
        # Every 9-trial milestone is strictly 3x3 (color x position) balanced.
        blocks = list(zip(LAYOUTS_6PERM, ORDERS_6PERM)) + list(zip(LAYOUTS_3SYM, ORDERS_6PERM[:3]))
        idx = 1
        for layout, order in blocks:
            for color in order:
                rows.append({
                    "回合ID": f"ID-{idx:02d}",
                    "分组(ID/OOD)": "ID",
                    "维度": "同分布",
                    "左中右布局": layout,
                    "目标": color,
                    "实际下发指令": PROMPTS[color],
                    "扰动实测说明": "标准布局无扰动",
                })
                idx += 1
    elif plan == "3sym":
        # 3 symmetric layouts x 9 trials each (only 2 layout switches across 27 ID trials).
        idx = 1
        for layout in LAYOUTS_3SYM:
            for rep in range(3):
                order = ("红黄蓝", "黄蓝红", "蓝红黄")[rep]
                for color in order:
                    rows.append({
                        "回合ID": f"ID-{idx:02d}",
                        "分组(ID/OOD)": "ID",
                        "维度": "同分布",
                        "左中右布局": layout,
                        "目标": color,
                        "实际下发指令": PROMPTS[color],
                        "扰动实测说明": "标准布局无扰动",
                    })
                    idx += 1
    else:
        raise ValueError(f"Unsupported plan: {plan}")

    for trial_id, dim, layout, target, prompt, note in OOD_SPECS:
        rows.append({
            "回合ID": trial_id,
            "分组(ID/OOD)": "OOD",
            "维度": dim,
            "左中右布局": layout,
            "目标": target,
            "实际下发指令": prompt,
            "扰动实测说明": note,
        })
    return rows


def layout_switches(rows):
    id_layouts = [r["左中右布局"] for r in rows if r["分组(ID/OOD)"] == "ID"]
    return sum(1 for a, b in zip(id_layouts, id_layouts[1:]) if a != b)


def init_session(session_dir, *, plan="6perm18", action_steps=25, max_seconds=60):
    session_dir = Path(session_dir)
    score_path = session_dir / "score.csv"
    if score_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing scorecard: {score_path}")
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "runs").mkdir(exist_ok=True)
    schedule = build_schedule(plan)
    id_count = sum(1 for r in schedule if r["分组(ID/OOD)"] == "ID")
    ood_count = sum(1 for r in schedule if r["分组(ID/OOD)"] == "OOD")
    meta = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "plan": plan,
        "id_trials": id_count,
        "ood_trials": ood_count,
        "total_trials": len(schedule),
        "id_layout_switches": layout_switches(schedule),
        "action_steps": action_steps,
        "max_seconds": max_seconds,
        "expert_sha256": MODEL,
        "pin": rpc.PIN,
    }
    (session_dir / "session.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    with score_path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for item in schedule:
            full = {k: "" for k in FIELDS}
            full.update(item)
            writer.writerow(full)
    return meta


def load_score(session_dir):
    score_path = Path(session_dir) / "score.csv"
    with score_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("score.csv header mismatch")
        return list(reader)


def save_score(session_dir, rows):
    score_path = Path(session_dir) / "score.csv"
    tmp = score_path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(score_path)


def build_run_command(session_dir, trial_row, meta):
    session_dir = Path(session_dir)
    runs_dir = session_dir / "runs"
    try:
        out_arg = str(runs_dir.resolve().relative_to(ROOT))
    except ValueError:
        out_arg = str(runs_dir)
    prompt = trial_row["实际下发指令"]
    trial_id = trial_row["回合ID"]
    std_mode = next((COLOR_MODES[c] for c, p in PROMPTS.items() if p == prompt), None)
    cmd = ["bash", "scripts/pi05_run.sh"]
    if std_mode is not None:
        cmd.extend([std_mode, "--execute"])
    else:
        cmd.extend(["custom", "--execute", "--task", prompt])
    cmd.extend([
        "--out-dir", out_arg,
        "--trial-id", trial_id,
        "--action-steps", str(meta["action_steps"]),
        "--max-seconds", str(meta["max_seconds"]),
    ])
    return " ".join(shlex.quote(x) for x in cmd)


def _count_mp4_frames(path):
    if av is None:
        return None
    with av.open(str(path)) as container:
        return sum(1 for _ in container.decode(video=0))


def inspect_run(run_dir, *, export_csv=True, expected_task=None):
    """Verify video/log integrity of one hardware trial and optionally export CSV tables."""
    run_dir = Path(run_dir)
    issues = []

    rec_path = run_dir / "recording.json"
    frames_path = run_dir / "frames.csv"
    meta_path = run_dir / "run_meta.json"
    jsonl_files = sorted(run_dir.glob("piper_dp_*.jsonl"))
    req_files = sorted(run_dir.glob("request_*.json"), key=lambda p: int(p.stem.split("_")[1]))
    resp_files = sorted(run_dir.glob("response_*.json"), key=lambda p: int(p.stem.split("_")[1]))
    pair_files = sorted(run_dir.glob("pair_*.png"), key=lambda p: int(p.stem.split("_")[1]))

    recording = json.loads(rec_path.read_text()) if rec_path.exists() else None
    if recording is None:
        issues.append("missing recording.json")
    run_meta = json.loads(meta_path.read_text()) if meta_path.exists() else None

    frames_rows = 0
    if frames_path.exists():
        with frames_path.open(newline="") as f:
            frames_rows = max(0, sum(1 for _ in csv.reader(f)) - 1)
    else:
        issues.append("missing frames.csv")

    video_frames = {}
    for view in ("fixed", "wrist"):
        vp = run_dir / f"{view}.mp4"
        if not vp.exists() or vp.stat().st_size == 0:
            issues.append(f"missing or empty {view}.mp4")
            video_frames[view] = 0
        else:
            cnt = _count_mp4_frames(vp)
            video_frames[view] = cnt
            if cnt is not None and cnt != frames_rows:
                issues.append(f"{view}.mp4 frames ({cnt}) != frames.csv rows ({frames_rows})")

    if recording is not None:
        if recording.get("errors"):
            issues.append(f"recording.json errors: {recording['errors']}")
        if recording.get("queue_drops", 0) != 0:
            issues.append(f"recording queue_drops={recording['queue_drops']}")
        if recording.get("captured_pairs") != recording.get("written_pairs"):
            issues.append(
                f"captured_pairs ({recording.get('captured_pairs')}) != written_pairs ({recording.get('written_pairs')})"
            )
        if recording.get("written_pairs") != frames_rows:
            issues.append(f"written_pairs ({recording.get('written_pairs')}) != frames.csv ({frames_rows})")

    if not jsonl_files:
        issues.append("missing piper_dp_*.jsonl")
        jsonl_path = None
    else:
        jsonl_path = jsonl_files[-1]

    # Parse RPC requests/responses
    tasks_seen = set()
    server_ms_by_seq = {}
    pins_ok = True
    for rf in req_files:
        req = json.loads(rf.read_text())
        if req.get("pin", {}).get("expert") != MODEL:
            pins_ok = False
        for obs in req.get("observations", []):
            tasks_seen.add(obs.get("task"))
    for sf in resp_files:
        resp = json.loads(sf.read_text())
        if resp.get("pin", {}).get("expert") != MODEL:
            pins_ok = False
        seq = int(sf.stem.split("_")[1])
        server_ms_by_seq[seq] = resp.get("server_ms")

    if not pins_ok:
        issues.append("RPC model expert SHA256 mismatch")
    if len(req_files) != len(resp_files):
        issues.append(f"request count ({len(req_files)}) != response count ({len(resp_files)})")
    if len(pair_files) < len(req_files):
        issues.append(f"pair_*.png count ({len(pair_files)}) < request count ({len(req_files)})")

    actual_task = None
    if len(tasks_seen) == 1:
        actual_task = next(iter(tasks_seen))
    elif len(tasks_seen) > 1:
        issues.append(f"multiple tasks in single run: {sorted(tasks_seen)}")
    elif recording and recording.get("task"):
        actual_task = recording["task"]
    elif run_meta and run_meta.get("task"):
        actual_task = run_meta["task"]

    if expected_task is not None and actual_task != expected_task:
        issues.append(f"task mismatch: actual={actual_task!r} != expected={expected_task!r}")

    # Parse JSONL and optionally export observations.csv / actions.csv / predictions.csv
    start_t = stop_t = last_t = None
    obs_rows = []
    act_rows = []
    pred_rows = []
    pred_count = 0
    cmd_count = 0
    inf_secs = []

    if jsonl_path is not None:
        with jsonl_path.open() as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                ev = json.loads(line)
                t = ev.get("time")
                if t is not None:
                    last_t = t
                kind = ev.get("event")
                if kind == "start":
                    start_t = t
                elif kind == "stop":
                    stop_t = t
                elif kind == "prediction":
                    chunk = ev.get("chunk", pred_count)
                    inf_s = ev.get("inference_seconds")
                    if inf_s is not None:
                        inf_secs.append(float(inf_s))
                    actions = ev.get("actions", [])
                    for step_i, act in enumerate(actions):
                        pred_rows.append([
                            chunk, t, inf_s, server_ms_by_seq.get(chunk, ""),
                            actual_task or "", step_i, *act,
                        ])
                    pred_count += 1
                elif kind == "command":
                    qpos = ev.get("feedback_qpos", [""] * 7)
                    eef = ev.get("feedback_eef_state", [""] * 7)
                    raw = ev.get("raw", [""] * 7)
                    safe = ev.get("safe", [""] * 7)
                    obs_rows.append([cmd_count, t, ev.get("chunk", ""), *qpos, *eef, ev.get("tracking_error", "")])
                    act_rows.append([cmd_count, t, ev.get("chunk", ""), *raw, *safe, ev.get("chunk_blend_alpha", "")])
                    cmd_count += 1

    end_t = stop_t if stop_t is not None else last_t
    elapsed_s = round(end_t - start_t, 2) if (start_t is not None and end_t is not None) else None

    exported = []
    if export_csv and jsonl_path is not None:
        with (run_dir / "observations.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["step_idx", "time", "chunk",
                        *[f"q{i}" for i in range(7)],
                        *[f"eef{i}" for i in range(7)],
                        "tracking_error"])
            w.writerows(obs_rows)
        exported.append("observations.csv")
        with (run_dir / "actions.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["step_idx", "time", "chunk",
                        *[f"raw_{i}" for i in range(7)],
                        *[f"safe_{i}" for i in range(7)],
                        "chunk_blend_alpha"])
            w.writerows(act_rows)
        exported.append("actions.csv")
        with (run_dir / "predictions.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["chunk", "time", "inference_seconds", "server_ms", "task", "step_in_chunk",
                        *[f"act_{i}" for i in range(7)]])
            w.writerows(pred_rows)
        exported.append("predictions.csv")

    return {
        "ok": len(issues) == 0,
        "run_dir": str(run_dir),
        "task": actual_task,
        "elapsed_s": elapsed_s,
        "chunks": pred_count if pred_count else len(req_files),
        "commands": cmd_count,
        "mean_inference_s": round(sum(inf_secs) / len(inf_secs), 4) if inf_secs else None,
        "frames_csv_rows": frames_rows,
        "video_frames": video_frames,
        "requests": len(req_files),
        "responses": len(resp_files),
        "pairs_png": len(pair_files),
        "exported_csvs": exported,
        "issues": issues,
    }


def record_trial(session_dir, trial_id, *, run_dir, select, grasp, carry, place,
                 outcome, first_fail, takeover, perturbation=None, note="",
                 allow_incomplete_run=False):
    session_dir = Path(session_dir)
    if outcome not in VALID_OUTCOMES:
        raise ValueError(f"Invalid outcome {outcome!r}, must be one of {VALID_OUTCOMES}")
    for name, val in (("select", select), ("grasp", grasp), ("carry", carry),
                      ("place", place), ("takeover", takeover)):
        if str(val) not in ("0", "1"):
            raise ValueError(f"{name} must be 0 or 1, got {val!r}")
    rows = load_score(session_dir)
    match = next((r for r in rows if r["回合ID"] == trial_id), None)
    if match is None:
        raise ValueError(f"Unknown trial_id: {trial_id}")
    if match["总结果"].strip():
        raise ValueError(
            f"Trial {trial_id} is already recorded ({match['总结果']}); refusing to overwrite historical record."
        )

    report = inspect_run(run_dir, export_csv=True, expected_task=match["实际下发指令"])
    if not report["ok"] and not allow_incomplete_run:
        raise ValueError(f"Run integrity check failed: {report['issues']}")

    try:
        rel_dir = str(Path(run_dir).resolve().relative_to(ROOT))
    except ValueError:
        rel_dir = str(run_dir)

    if perturbation is not None:
        match["扰动实测说明"] = perturbation
    match["选对目标(0/1)"] = str(select)
    match["抓起(0/1)"] = str(grasp)
    match["搬运(0/1)"] = str(carry)
    match["松爪直立入盘(0/1)"] = str(place)
    match["总结果"] = outcome
    match["首个失败阶段"] = first_fail
    match["人工接管(0/1)"] = str(takeover)
    match["总耗时s"] = "" if report["elapsed_s"] is None else f"{report['elapsed_s']:.2f}"
    match["推理chunk数"] = str(report["chunks"])
    match["证据目录"] = rel_dir
    match["备注"] = note
    save_score(session_dir, rows)
    return report


def format_summary(session_dir):
    session_dir = Path(session_dir)
    rows = load_score(session_dir)
    done = [r for r in rows if r["总结果"].strip()]
    id_rows = [r for r in rows if r["分组(ID/OOD)"] == "ID"]
    ood_rows = [r for r in rows if r["分组(ID/OOD)"] == "OOD"]
    id_done = [r for r in id_rows if r["总结果"].strip()]
    ood_done = [r for r in ood_rows if r["总结果"].strip()]

    lines = [
        f"=== {len(rows)} 轮实机评测实时简报 ({session_dir.name}) ===",
        f"总进度: {len(done)}/{len(rows)} (ID: {len(id_done)}/{len(id_rows)}, OOD: {len(ood_done)}/{len(ood_rows)})",
    ]
    if id_done:
        n = len(id_done)
        s_sel = sum(int(r["选对目标(0/1)"]) for r in id_done)
        s_grp = sum(int(r["抓起(0/1)"]) for r in id_done)
        s_car = sum(int(r["搬运(0/1)"]) for r in id_done)
        s_plc = sum(int(r["松爪直立入盘(0/1)"]) for r in id_done)
        s_ok = sum(1 for r in id_done if r["总结果"] == "成功")
        s_to = sum(int(r["人工接管(0/1)"]) for r in id_done)
        lines.append(
            f"[阶段A ID 分阶段] 选对目标 {s_sel}/{n} ({100*s_sel/n:.1f}%) | "
            f"抓起 {s_grp}/{n} ({100*s_grp/n:.1f}%) | 搬运 {s_car}/{n} ({100*s_car/n:.1f}%) | "
            f"直立入盘 {s_plc}/{n} ({100*s_plc/n:.1f}%) | 自主总成功 {s_ok}/{n} ({100*s_ok/n:.1f}%) | 接管 {s_to}"
        )
        per_color = []
        for c in ("红", "黄", "蓝"):
            sub = [r for r in id_done if r["目标"] == c]
            if sub:
                ok = sum(1 for r in sub if r["总结果"] == "成功")
                per_color.append(f"{c}:{ok}/{len(sub)}")
        lines.append("[阶段A 按颜色] " + " | ".join(per_color))
        fails = Counter(r["首个失败阶段"] for r in id_done if r["总结果"] != "成功")
        if fails:
            lines.append("[阶段A 失败分布] " + ", ".join(f"{k}:{v}" for k, v in fails.most_common()))

    if ood_done:
        lines.append("[阶段B OOD 明细]")
        for r in ood_done:
            lines.append(
                f"  - {r['回合ID']} ({r['维度']}): 结果={r['总结果']}, "
                f"阶段={r['选对目标(0/1)']}/{r['抓起(0/1)']}/{r['搬运(0/1)']}/{r['松爪直立入盘(0/1)']}, "
                f"首败={r['首个失败阶段']}"
            )

    times = [float(r["总耗时s"]) for r in done if r["总耗时s"].strip()]
    if times:
        avg_t = sum(times) / len(times)
        rem = len(rows) - len(done)
        lines.append(
            f"[耗时统计] 已录平均单轮运动 {avg_t:.1f}s (累计 {sum(times)/60:.1f}min)，"
            f"剩余 {rem} 轮 (按含摆位~2.5min/轮估算约 {rem*2.5:.0f}min)"
        )
    return "\n".join(lines)


def finalize_session(session_dir):
    session_dir = Path(session_dir)
    rows = load_score(session_dir)
    checked = 0
    all_issues = {}
    for r in rows:
        ev = r["证据目录"].strip()
        if not ev:
            continue
        p = Path(ev)
        if not p.is_absolute():
            p = ROOT / p
        rep = inspect_run(p, export_csv=True, expected_task=r["实际下发指令"])
        checked += 1
        if not rep["ok"]:
            all_issues[r["回合ID"]] = rep["issues"]

    summary_text = format_summary(session_dir)
    (session_dir / "SUMMARY.md").write_text(summary_text + "\n")

    # Compute SHA256SUMS for all files inside session_dir (excluding SHA256SUMS itself)
    lines = []
    for file in sorted(p for p in session_dir.rglob("*") if p.is_file() and p.name != "SHA256SUMS"):
        h = hashlib.sha256()
        with file.open("rb") as f:
            for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {file.relative_to(session_dir)}")
    (session_dir / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    return {
        "checked_trials": checked,
        "total_trials": len(rows),
        "issues": all_issues,
        "hashed_files": len(lines),
        "backup_cmd": f"tar -czvf {session_dir.name}_backup.tar.gz -C {shlex.quote(str(session_dir.parent))} {shlex.quote(session_dir.name)}",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("session_dir", type=Path)
    p_init.add_argument("--plan", choices=("6perm18", "6perm", "3sym"), default="6perm18")
    p_init.add_argument("--action-steps", type=int, default=25)
    p_init.add_argument("--max-seconds", type=int, default=60)

    p_cmd = sub.add_parser("command")
    p_cmd.add_argument("session_dir", type=Path)
    p_cmd.add_argument("trial_id")

    p_ins = sub.add_parser("inspect")
    p_ins.add_argument("run_dir", type=Path)
    p_ins.add_argument("--no-export-csv", action="store_true")
    p_ins.add_argument("--expected-task", default=None)

    p_rec = sub.add_parser("record")
    p_rec.add_argument("session_dir", type=Path)
    p_rec.add_argument("trial_id")
    p_rec.add_argument("--run-dir", type=Path, required=True)
    p_rec.add_argument("--select", choices=("0", "1"), required=True)
    p_rec.add_argument("--grasp", choices=("0", "1"), required=True)
    p_rec.add_argument("--carry", choices=("0", "1"), required=True)
    p_rec.add_argument("--place", choices=("0", "1"), required=True)
    p_rec.add_argument("--outcome", choices=VALID_OUTCOMES, required=True)
    p_rec.add_argument("--first-fail", required=True)
    p_rec.add_argument("--takeover", choices=("0", "1"), required=True)
    p_rec.add_argument("--perturbation", default=None)
    p_rec.add_argument("--note", default="")
    p_rec.add_argument("--allow-incomplete-run", action="store_true")

    p_sum = sub.add_parser("summary")
    p_sum.add_argument("session_dir", type=Path)

    p_fin = sub.add_parser("finalize")
    p_fin.add_argument("session_dir", type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "init":
        meta = init_session(args.session_dir, plan=args.plan,
                            action_steps=args.action_steps, max_seconds=args.max_seconds)
        print(json.dumps(meta, ensure_ascii=False, indent=2))
    elif args.cmd == "command":
        meta = json.loads((args.session_dir / "session.json").read_text())
        rows = load_score(args.session_dir)
        row = next((r for r in rows if r["回合ID"] == args.trial_id), None)
        if row is None:
            raise SystemExit(f"Unknown trial_id: {args.trial_id}")
        print(build_run_command(args.session_dir, row, meta))
    elif args.cmd == "inspect":
        rep = inspect_run(args.run_dir, export_csv=not args.no_export_csv,
                          expected_task=args.expected_task)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["ok"] else 1
    elif args.cmd == "record":
        rep = record_trial(
            args.session_dir, args.trial_id, run_dir=args.run_dir,
            select=args.select, grasp=args.grasp, carry=args.carry, place=args.place,
            outcome=args.outcome, first_fail=args.first_fail, takeover=args.takeover,
            perturbation=args.perturbation, note=args.note,
            allow_incomplete_run=args.allow_incomplete_run,
        )
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        print(format_summary(args.session_dir))
    elif args.cmd == "summary":
        print(format_summary(args.session_dir))
    elif args.cmd == "finalize":
        res = finalize_session(args.session_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if not res["issues"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
