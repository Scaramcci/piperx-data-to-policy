"""Serialize local pi05_run launches across all four modes."""
from contextlib import contextmanager
import fcntl
import time


MIN_INTERVAL = 10.0


@contextmanager
def run_slot(outputs):
    outputs.mkdir(parents=True, exist_ok=True)
    # Keep the lock inode stable. Replace the timestamp separately.
    stamp = outputs / ".pi05_last_exit"
    with (outputs / ".pi05_run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("已有真机任务正在启动或运行，本次未启动。") from None
        if stamp.exists():
            previous = stamp.read_text().strip()
            # A killed process may have released the lock without recording an exit.
            now = time.monotonic()
            elapsed = 0.0 if previous == "active" else max(0.0, now - float(previous))
            remaining = MIN_INTERVAL - elapsed
            if remaining > 0:
                print(f"两次真机运行至少间隔 10 秒，还需等待 {remaining:.1f} 秒。", flush=True)
                time.sleep(remaining)
        tmp = stamp.with_suffix(".tmp")
        tmp.write_text("active")
        tmp.replace(stamp)
        try:
            yield
        finally:
            tmp.write_text(str(time.monotonic()))
            tmp.replace(stamp)
