"""PTY integration check with real LeRobot v3 and synthetic frames. Never passes --live."""
import json
import os
from pathlib import Path
import pty
import select
import signal
import sys
import tempfile
import time

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "record_manual.py"


def exercise(out, mode):
    pid, fd = pty.fork()
    if not pid:
        os.execv(sys.executable, [sys.executable, "-B", str(SCRIPT), "--save-path", str(out),
                                  "--episode-seconds", "1", "--fps", "5", "--dataset-name", mode])
    buf = bytearray()
    log = bytearray()

    def expect(text, timeout=30):
        deadline = time.monotonic() + timeout
        needle = text.encode()
        while needle not in buf:
            if not select.select([fd], [], [], max(0, deadline-time.monotonic()))[0]:
                raise TimeoutError(text)
            chunk = os.read(fd, 8192)
            if not chunk:
                raise EOFError(text)
            buf.extend(chunk)
            log.extend(chunk)
        del buf[:buf.index(needle) + len(needle)]

    try:
        expect("等待第 1 条")
        os.write(fd, b"\n")
        expect("Start recording episode 1")
        os.write(fd, b"\n\n")  # must not be accepted at the next prompt
        expect("等待第 2 条")
        time.sleep(1.3)
        assert not select.select([fd], [], [], 0)[0] and b"Start recording episode 2" not in buf
        os.write(fd, b"\n")
        expect("Start recording episode 2")
        if mode == "saving":
            expect("正在保存第 2 条")
        elif mode == "partial":
            time.sleep(0.4)
        else:
            expect("等待第 3 条")
        os.write(fd, b"\x03")
        total = 1 if mode == "partial" else 2
        expect(f"已封存 {total} 条")
        _, status = os.waitpid(pid, 0)
        pid = None
        assert status == 0
    finally:
        (out / f"{mode}.log").write_bytes(log)
        os.close(fd)
        if pid:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
    root, = out.glob(f"synthetic_{mode}_*")
    meta = json.loads((root / "meta/piper_capture.json").read_text())
    assert meta["interrupted"] and meta["completed_episodes"] == total
    assert meta["synthetic"] and meta["start_mode"] == "manual_enter"
    if mode == "partial":
        assert meta["aborted_episode"]["number"] == 2
        assert 0 < meta["aborted_episode"]["frames"] < 5
    else:
        assert "aborted_episode" not in meta
    return root, total


if __name__ == "__main__":
    out = Path(tempfile.mkdtemp(prefix="manual_", dir=Path(sys.argv[1]).resolve()))
    print(out, flush=True)
    runs = [exercise(out, mode) for mode in ("saving", "complete", "partial")]
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    for root, n in runs:
        dataset = LeRobotDataset("local/" + root.name, root=root, video_backend="pyav")
        assert dataset.num_episodes == n and dataset.num_frames == n * 5
        for i in range(n*5):
            frame = dataset[i]
            assert int(frame["episode_index"]) == i//5
            assert frame["task"].startswith("SYNTHETIC")
            assert frame["action"].shape == (7,)
            for cam in ("wrist","third"):
                assert frame[f"observation.images.{cam}"].shape == (3,48,64)
        print(f"PASS {root.name} episodes={n}, frames={n*5}, both cameras")
