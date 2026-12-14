"""Exercise the two-Enter loop in a real terminal using synthetic RGB and LeRobot."""
from collections import Counter
import json
import os
from pathlib import Path
import pty
import select
import signal
import sys
import tempfile
import time

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from scripts.record_manual import COLORS, SHORT_COLORS, color_plan, layout_plan, single_plan


def exercise(out, color, start, count, interrupt=False, rounds=None, retry=False):
    single = color in SHORT_COLORS
    if single:
        plan = single_plan(SHORT_COLORS[color], rounds)
    else:
        plan = layout_plan(rounds) if rounds else color_plan(color, 20)
    size = ["--rounds", str(rounds)] if rounds else ["--per-color", "20"]
    total = len(plan)
    pid, fd = pty.fork()
    if pid == 0:
        os.execv(sys.executable, [sys.executable, "-B", str(PROJECT / "scripts/record_manual.py"),
                                  "--save-path", str(out), "--fps", "15", "--dataset-name", color,
                                  "--color", color, *size, "--start-at", str(start)])
    buf = bytearray()
    log = (out / f"{color}.log").open("wb")

    def expect(text):
        deadline = time.monotonic() + 30
        needle = text.encode()
        while needle not in buf:
            if not select.select([fd], [], [], max(0, deadline-time.monotonic()))[0]:
                raise TimeoutError(text)
            chunk = os.read(fd, 8192)
            if not chunk:
                raise EOFError(text)
            buf.extend(chunk)
            log.write(chunk)
            log.flush()
        del buf[:buf.index(needle) + len(needle)]

    try:
        for i in range(start, start + count + int(interrupt)):
            if rounds:
                s = plan[i - 1]
                if i > start and (i - 1) % (rounds if single else 3 * rounds) == 0:
                    expect("【更换布局】")
                expect(f"抓【{s['target_position']} · {COLORS[s['color']]}色】")
            expect(f"计划 {i}/{total}")
            expect(f"等待第 {i} 条")
            if i == start + 1:
                time.sleep(0.7)
                # The rest of the waiting prompt or encoder diagnostics may arrive separately.
                while select.select([fd], [], [], 0)[0]:
                    chunk = os.read(fd, 8192)
                    assert chunk
                    log.write(chunk)
                    buf.extend(chunk)
                assert "正在录制".encode() not in buf
            if retry and i == start:
                os.write(fd, b"\n")
                expect(f"正在录制第 {i} 条")
                time.sleep(0.35)
                os.write(fd, "f 掉落\n".encode())
                expect(f"复位后重试第 {i} 条")
                expect(f"等待第 {i} 条")
            os.write(fd, b"\n")
            expect(f"正在录制第 {i} 条")
            time.sleep(0.23 if i % 2 else 0.32)
            if i == start + count:
                break
            os.write(fd, b"\n\n")  # stop plus stray Enter during save
            expect(f"第 {i} 条已保存")
        if not interrupt:
            expect("计划已录完")
            os.write(fd, b"\n")
            time.sleep(0.15)
        os.write(fd, b"\x03")
        expect(f"已封存 {count + int(retry)} 条")
        _, status = os.waitpid(pid, 0)
        pid = None
        assert status == 0
    finally:
        log.close()
        os.close(fd)
        if pid:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
    prefix = "milk_" + SHORT_COLORS[color] if single else color
    root, = out.glob(f"synthetic_{prefix}_*")
    meta = json.loads((root / "meta/piper_capture.json").read_text())
    assert meta["completed_episodes"] == count + int(retry) and meta["synthetic"]
    assert meta["stop_mode"] == "enter" and meta["interrupted"]
    if interrupt:
        assert meta["aborted_episode"]["slot"] == start+count
    else:
        assert meta["exit_phase"] == "quota_reached"
    rows = meta["episodes"]
    assert len(rows) == count + int(retry)
    assert Counter(row["color"] for row in rows) == meta["saved_by_color"]
    if retry:
        assert rows[0]["slot"] == rows[1]["slot"] == start
        assert rows[0]["outcome"] == "failure" and rows[0]["failure_reason"] == "掉落"
        assert rows[0]["quality_status"] == "excluded"
        rows = rows[1:]
    if rounds:
        assert meta["rounds_per_layout"] == rounds and meta["planned_episodes"] == total
        assert meta["next_slot"] == (start + count if interrupt else None)
        for row, expected in zip(rows, plan[start-1:start-1+count], strict=True):
            for key in ("block", "planned_layout", "left_to_right", "target_position", "round_in_layout"):
                assert row[key] == expected[key]
    elif color == "all":
        assert meta["saved_by_color"] == {"red": 20, "blue": 20, "yellow": 20}
        assert len({r["frames"] for r in rows}) > 1
        assert [r["color"] for r in rows[:3]] == ["red", "blue", "yellow"]
    for j, row in enumerate(rows):
        assert row["slot"] == start + j and row["episode_index"] == j + int(retry)
        assert row["color"] == plan[start+j-1]["color"]
        assert row["frames"] > 0 and row["outcome"] == "pending_review"
    return root, meta["episodes"]


def verify(root, rows):
    import av
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    ds = LeRobotDataset("local/" + root.name, root=root, video_backend="pyav")
    assert ds.num_episodes == len(rows) and ds.num_frames == sum(r["frames"] for r in rows)
    for camera in ("wrist", "third"):
        video, = (root / "videos" / f"observation.images.{camera}").rglob("*.mp4")
        with av.open(str(video)) as reader:
            assert sum(1 for _ in reader.decode(video=0)) == ds.num_frames
    offset = 0
    for row in rows:
        item = ds[offset]
        assert int(item["episode_index"]) == row["episode_index"]
        assert item["task"] == row["task"] == f"SYNTHETIC - Pick up the {row['color']} milk carton and place it in the tray."
        assert item["observation.images.wrist"].mean() < item["observation.images.third"].mean()
        offset += row["frames"]
    print("PASS", root.name, ds.num_episodes, ds.num_frames, Counter(r["color"] for r in rows))


if __name__ == "__main__":
    for name in (*COLORS, "all"):
        slots = color_plan(name, 20)
        for color in COLORS if name == "all" else [name]:
            subset = [slot for slot in slots if slot["color"] == color]
            assert len(subset) == 20
            assert sorted(Counter(s["planned_layout"] for s in subset).values()) == [4]*5
    out = Path(tempfile.mkdtemp(prefix="colors_", dir=Path(sys.argv[1]).resolve()))
    print(out, flush=True)
    runs = [exercise(out,"all",1,60), exercise(out,"yellow",19,1,True)]
    for rounds, start, count, interrupt in [(10, 28, 6, True), (15, 268, 3, False)]:
        block_out = out / str(rounds)
        block_out.mkdir()
        runs.append(exercise(block_out, "all", start, count, interrupt, rounds))
    for color, start, count, interrupt in [("y", 9, 4, True), ("r", 59, 2, False), ("b", 60, 1, False)]:
        runs.append(exercise(out, color, start, count, interrupt, 10, retry=color == "y"))
    for run in runs:
        verify(*run)
