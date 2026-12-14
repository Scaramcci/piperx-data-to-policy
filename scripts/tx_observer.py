"""Read local SocketCAN echoes independently. Does not send or change forwarding."""
import json
import threading
import time


class TxObserver:
    def __init__(self, can, channel, ids):
        filters = [{"can_id": key, "can_mask": 0x7FF, "extended": False} for key in sorted(ids)]
        self.bus = can.Bus(interface="socketcan", channel=channel, can_filters=filters,
                           ignore_config=True)
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.error = None
        self.events = None
        self.worker = threading.Thread(target=self._read, name="local-tx-echo", daemon=True)
        self.worker.start()

    def _read(self):
        try:
            while not self.stop.is_set():
                msg = self.bus.recv(timeout=0.05)
                if msg is None or msg.is_rx or msg.is_error_frame or msg.is_remote_frame:
                    continue
                ts = round(msg.timestamp * 1e9)
                with self.lock:
                    if self.events is not None and ts >= self.start_ns:
                        self.events.append((ts, msg.arbitration_id, bytes(msg.data).hex()))
        except Exception as exc:
            self.error = str(exc)

    def begin(self):
        with self.lock:
            self.start_ns = time.time_ns()
            self.events = []

    def finish(self, root, episode, frame_times):
        with self.lock:
            events, self.events = self.events, None
        # Only retain sends in this episode. Never carry a previous slot into a new one.
        events = [e for e in events if e[0] <= frame_times[-1][3]]
        path = root / "tx" / f"episode_{episode:06d}.jsonl"
        path.parent.mkdir(exist_ok=True)
        with path.open("x", encoding="utf8") as stream:
            for ts, code, payload in events:
                stream.write(json.dumps(dict(timestamp_ns=ts, can_id=code, data_hex=payload)) + "\n")
        seen = set()
        complete_ns = None
        for ts, code, _ in events:
            seen.add(code)
            if {0x155, 0x156, 0x157, 0x159} <= seen:
                complete_ns = ts
                break
        first = next((i for i, (_, _, ta, ts) in enumerate(frame_times)
                      if complete_ns is not None and ts >= complete_ns and ta >= self.start_ns), None)
        return dict(source="local_socketcan_echo", path=str(path.relative_to(root)),
                    window_start_ns=self.start_ns, events=len(events), error=self.error,
                    first_frame_with_all_ids=first,
                    pre_start_target_frames=sum(ta < self.start_ns for _, _, ta, _ in frame_times))

    def close(self):
        self.stop.set()
        self.worker.join(timeout=1)
        self.bus.shutdown()
