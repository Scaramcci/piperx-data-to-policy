"""Transport boundary, feedback assembly and a local fail-closed motion gate."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from threading import Event, Lock, Thread
from time import monotonic_ns
from typing import Protocol

AXES = (*(f"joint_{i}" for i in range(1, 7)), "gripper")
UNITS = ("rad",) * 6 + ("m",)
CAMERAS = ("fixed", "wrist")
STREAMS = ("leader", "follower", *CAMERAS, "link")
GROUPS = {"joints_12": 2, "joints_34": 2, "joints_56": 2, "gripper": 1, "status": 0}
Target = tuple[float, ...]


def vector(values: Sequence[float], size: int = len(AXES)) -> Target:
    values = tuple(values)
    if len(values) != size or any(type(value) not in (int, float) or not isfinite(value) for value in values):
        raise ValueError(f"expected {size} finite numeric values")
    return values


def named(values: Target) -> dict[str, float]:
    return dict(zip(AXES, values, strict=True))


@dataclass(frozen=True)
class FeedbackPacket:
    receive_ns: int
    values: Target
    raw_ref: str
    mode: str | None = None
    status: str | None = None


def assemble_state(packets: Mapping[str, FeedbackPacket], now_ns: int,
                   max_age_ns: int, max_span_ns: int) -> dict:
    if packets.keys() != GROUPS.keys():
        raise ValueError("feedback packet groups missing or unknown")
    times = {key: packets[key].receive_ns for key in GROUPS}
    if any(type(ts) is not int or ts < 0 or ts > now_ns for ts in times.values()):
        raise ValueError("invalid feedback timestamp")
    oldest, newest = min(times.values()), max(times.values())
    if now_ns - oldest > max_age_ns:
        raise ValueError("feedback packet expired")
    if newest - oldest > max_span_ns:
        raise ValueError("feedback snapshot skew")
    if any(not packet.raw_ref for packet in packets.values()):
        raise ValueError("feedback raw CAN reference missing")
    status = packets["status"]
    if not status.mode or not status.status:
        raise ValueError("feedback mode/status missing")
    values = tuple(value for group, size in GROUPS.items()
                   for value in vector(packets[group].values, size))
    return {
        "values": named(values), "host_receive_ns": newest, "packet_receive_ns": times,
        "snapshot_span_ns": newest - oldest,
        "raw_can_refs": {key: packets[key].raw_ref for key in GROUPS},
        "mode": status.mode, "status": status.status, "valid": True,
    }


@dataclass(frozen=True)
class TxFrame:
    host_ns: int
    can_id: int
    payload_hex: str
    send_result: str


@dataclass(frozen=True)
class SendResult:
    ok: bool
    frames: tuple[TxFrame, ...]
    detail: str


@dataclass(frozen=True)
class StopResult:
    ok: bool
    feedback: Mapping[str, object]
    feedback_confirmed: bool = False


class Transport(Protocol):
    """Reads use the host monotonic clock. Writes and stop use independent paths.

    The adapter must check cancellation at protocol dispatch, fence further writes
    when stop starts, and report partial writes. Stop must return within its bound
    even if read/send is stalled. Each condition needs adapter-level verification.
    """

    def read_state(self) -> Mapping[str, FeedbackPacket]: ...
    def send_target(self, target: Target, cancelled: Event) -> SendResult: ...
    def stop(self) -> StopResult: ...


@dataclass(frozen=True)
class Timing:
    max_age_ns: Mapping[str, int]
    max_span_ns: int
    poll_ns: int

    def __post_init__(self):
        if self.max_age_ns.keys() != set(STREAMS):
            raise ValueError("freshness required for every stream")
        if any(type(value) is not int or value <= 0
               for value in (*self.max_age_ns.values(), self.max_span_ns, self.poll_ns)):
            raise ValueError("timing bounds must be positive integer nanoseconds")
        if self.poll_ns > min(self.max_age_ns.values()):
            raise ValueError("watchdog poll exceeds freshness budget")
        object.__setattr__(self, "max_age_ns", dict(self.max_age_ns))


@dataclass(frozen=True)
class MotionLimits:
    lower: Target
    upper: Target
    max_speed: Target
    mapping_evidence: str
    stop_verification: str
    stop_timeout_ns: int
    allowed_mode_status: tuple[tuple[str, str], ...]

    def __post_init__(self):
        for key in ("lower", "upper", "max_speed"):
            object.__setattr__(self, key, vector(getattr(self, key)))
        if any(lo >= hi or speed <= 0
               for lo, hi, speed in zip(self.lower, self.upper, self.max_speed, strict=True)):
            raise ValueError("invalid position or speed bounds")
        if any(not isinstance(value, str) or not value.strip()
               for value in (self.mapping_evidence, self.stop_verification)):
            raise ValueError("mapping and stop verification required")
        if type(self.stop_timeout_ns) is not int or self.stop_timeout_ns <= 0:
            raise ValueError("stop deadline must be a positive number of nanoseconds")
        if not self.allowed_mode_status or any(
            not isinstance(pair, (list, tuple)) or len(pair) != 2
            or any(not isinstance(value, str) or not value.strip() for value in pair)
            for pair in self.allowed_mode_status
        ):
            raise ValueError("verified mode and status required")
        object.__setattr__(self, "allowed_mode_status", tuple(map(tuple, self.allowed_mode_status)))

    def verify_state(self, state: Mapping) -> Target:
        if (state["mode"], state["status"]) not in self.allowed_mode_status:
            raise ValueError("feedback mode/status is outside verified values")
        measured = vector(tuple(state["values"][axis] for axis in AXES))
        if not self.contains(measured):
            raise ValueError("feedback position is outside verified limits")
        return measured

    def contains(self, target: Target) -> bool:
        return all(lo <= value <= hi for value, lo, hi in zip(target, self.lower, self.upper, strict=True))

    def limit(self, target: Target, previous: Target, elapsed_ns: int) -> Target:
        limited = []
        for value, old, lo, hi, speed in zip(target, previous, self.lower, self.upper,
                                              self.max_speed, strict=True):
            step = speed * elapsed_ns / 1e9
            limited.append(min(max(value, lo, old - step), hi, old + step))
        return tuple(limited)


@dataclass(frozen=True)
class Permit:
    session_id: str
    episode_id: str
    expires_ns: int
    supervisor: str
    onsite_check: str


class MotionGate:
    """One local permit and at most one queued command per episode."""

    def __init__(self, transport: Transport, timing: Timing, *, dry_run: bool = True,
                 limits: MotionLimits | None = None, clock: Callable[[], int] = monotonic_ns):
        self.transport, self.timing, self.limits, self.clock = transport, timing, limits, clock
        self.dry_run = dry_run
        self._lock = Lock()
        self._closed = Event()
        self._cancelled = Event()
        self._stop_done = Event()
        self._stream_times: dict[str, int] = {}
        self._recording = False
        self._permit: Permit | None = None
        self._pending: Target | None = None
        self._fault: dict | None = None
        self._stop_report: dict | None = None
        self._previous: Target | None = None
        self._last_send_ns: int | None = None
        self._watchdog = Thread(target=self._watch, daemon=True, name="local-motion-watchdog")
        self._watchdog.start()

    @property
    def fault(self) -> dict | None:
        with self._lock:
            return self._fault

    def observe(self, stream: str, receive_ns: int) -> None:
        with self._lock:
            now_ns = self.clock()
            previous = self._stream_times.get(stream, -1)
            if (stream not in self.timing.max_age_ns or type(receive_ns) is not int
                    or not 0 <= receive_ns <= now_ns or receive_ns <= previous):
                raise ValueError(f"invalid or repeated timestamp for {stream}")
            expired = self._recording and now_ns - previous > self.timing.max_age_ns[stream]
            if not expired:
                self._stream_times[stream] = receive_ns
        if expired:
            self.trip(f"stale_{stream}")
            raise ValueError(f"stream gap exceeded freshness budget: {stream}")

    def _stale(self, now_ns: int) -> str | None:
        for stream, max_age in self.timing.max_age_ns.items():
            received = self._stream_times.get(stream)
            if received is None or now_ns - received > max_age:
                return stream
        return None

    def start_recording(self) -> None:
        with self._lock:
            if self._fault or self._stale(self.clock()):
                raise RuntimeError("required streams are not ready")
            self._recording = True

    def arm(self, permit: Permit, session_id: str, episode_id: str,
            state: Mapping, *, recording: bool) -> None:
        with self._lock:
            now_ns = self.clock()
            if (self.dry_run or self._closed.is_set() or self._fault or self._permit or not recording
                    or not self._recording or self.limits is None or self._stale(now_ns)
                    or (permit.session_id, permit.episode_id) != (session_id, episode_id)
                    or type(permit.expires_ns) is not int or permit.expires_ns <= now_ns
                    or not permit.supervisor.strip() or not permit.onsite_check.strip()):
                raise RuntimeError("arm refused")
            measured = self.limits.verify_state(state)
            self._previous, self._last_send_ns = measured, now_ns
            self._permit = permit

    def queue(self, target: Target) -> bool:
        with self._lock:
            if self._fault or self._permit is None or self._pending is not None:
                return False
            self._pending = target
            return True

    def claim(self) -> tuple[Target, Event] | None:
        self.check()
        with self._lock:
            if self._permit is None or self._pending is None or self._cancelled.is_set():
                return None
            previous, last_ns = self._previous, self._last_send_ns
            now_ns = self.clock()
            target = self.limits.limit(self._pending, previous, now_ns - last_ns)
            self._pending = None
            return target, self._cancelled

    def sent(self, target: Target, start_ns: int) -> None:
        with self._lock:
            self._previous, self._last_send_ns = target, start_ns

    def _watch(self) -> None:
        while not self._closed.wait(self.timing.poll_ns / 1e9):
            self.check()

    def check(self) -> None:
        with self._lock:
            if not self._recording:
                return
            now_ns = self.clock()
            expired = self._permit is not None and now_ns >= self._permit.expires_ns
            stream = self._stale(now_ns)
        if expired or stream:
            self.trip("permit_expired" if expired else f"stale_{stream}")

    def trip(self, reason: str) -> None:
        with self._lock:
            if self._fault is not None:
                return
            now_ns = self.clock()
            self._fault = {"reason": reason, "host_ns": now_ns}
            self._cancelled.set()
            had_permit = self._permit is not None
            self._recording = False
            self._permit = self._pending = None
            self._stop_report = {"trigger": reason, "host_ns": now_ns, "called": had_permit,
                                 "ok": None, "feedback_confirmed": None, "feedback": None}
        if not had_permit:
            self._stop_done.set()
            return
        Thread(target=self._invoke_stop, daemon=True, name="local-stop").start()

    def _invoke_stop(self) -> None:
        try:
            result = self.transport.stop()
            self._stop_report.update(ok=result.ok, feedback=dict(result.feedback),
                                     feedback_confirmed=result.feedback_confirmed)
        except Exception as exc:
            self._stop_report.update(ok=False, error=repr(exc))
        finally:
            ended = self.clock()
            self._stop_report["end_ns"] = ended
            self._stop_report["within_timeout"] = (
                ended - self._stop_report["host_ns"] <= self.limits.stop_timeout_ns
            )
            self._stop_done.set()

    def close(self, reason: str) -> dict:
        self.trip(reason)
        self._closed.set()
        started = self._fault["host_ns"]
        bound = self.limits.stop_timeout_ns if self.limits is not None else 0
        remaining = max(0, started + bound - self.clock()) / 1e9
        if not self._stop_done.wait(timeout=remaining):
            return {"trigger": self._fault["reason"], "host_ns": started, "called": True, "ok": None,
                    "within_timeout": False, "feedback_confirmed": False, "feedback": None,
                    "error": "stop result unavailable at deadline"}
        return dict(self._stop_report)
