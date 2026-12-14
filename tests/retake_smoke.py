"""PTY session, genuine LeRobot encoder and reader, synthetic frames only."""
from pathlib import Path
import sys
import os
import select
import pty
import signal
import time
import tempfile
import json
from manual_color_smoke import PROJECT, verify
from scripts.record_manual import retake_plan, COLORS

version, plan = retake_plan()
out = Path(tempfile.mkdtemp(prefix="retake_", dir=Path(sys.argv[1]).resolve()))
print(out, flush=True)
pid, fd = pty.fork()
if pid == 0:
    os.execv(sys.executable, [sys.executable, "-B", str(PROJECT / "scripts/record_manual.py"),
                              "--color", "retake", "--save-path", str(out), "--fps", "15"])
buf = bytearray()
log = (out / "session.log").open("wb")


def expect(msg):
    deadline = time.monotonic()+30
    while msg.encode() not in buf:
        if not select.select([fd], [], [], max(0, deadline-time.monotonic()))[0]:
            raise TimeoutError(msg)
        data = os.read(fd, 8192)
        if not data:
            raise EOFError(msg)
        buf.extend(data)
        log.write(data)
        log.flush()
    del buf[:buf.index(msg.encode())+len(msg.encode())]


try:
    for s in plan:
        i = s['slot']
        if i in (2, 12, 32, 33, 34):
            expect("【更换布局】")
        if i in (22, 36):
            expect("【换目标颜色】")
        if i >= 36:
            expect("可选优化")
        expect('  '.join(s['left_to_right']))
        expect(f"抓【{s['target_position']} · {COLORS[s['color']]}色】")
        expect(f"补录 {i}/37")
        expect(f"等待第 {i} 条")
        if i == 22:
            os.write(fd, b"\n")
            expect("正在录制第 22 条")
            time.sleep(.28)
            os.write(fd, "f 掉落\n".encode())
            expect("复位后重试第 22 条")
            expect("等待第 22 条")
        os.write(fd, b"\n")
        expect(f"正在录制第 {i} 条")
        time.sleep(.24)
        os.write(fd, b"\n\n")
        expect(f"第 {i} 条已保存")
    expect("计划已录完")
    os.write(fd, b"\x03")
    expect("已封存 38 条")
    _, status = os.waitpid(pid, 0)
    pid = None
    assert status == 0
finally:
    os.close(fd)
    log.close()
    if pid:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)
root, = out.glob('synthetic_milk_retake_*')
m = json.loads((root/'meta/piper_capture.json').read_text())
assert m['plan_version']==version and m['synthetic'] and m['next_slot'] is None
assert m['episodes'][21]['failure_reason']=='掉落'
assert [e['retake_id'] for e in m['episodes'] if e['outcome']!='failure']==[s['retake_id'] for s in plan]
verify(root, m['episodes'])
