"""Deterministic fake transport and capture fixture. No device I/O."""

from time import monotonic_ns

from src.hardware_adapter import (
    AXES, CAMERAS, GROUPS, STREAMS, FeedbackPacket, MotionLimits, SendResult,
    StopResult, Timing, TxFrame,
)

FAKE_TIMING = Timing(dict.fromkeys(STREAMS, 250_000_000), 20_000_000, 5_000_000)
FAKE_LIMITS = MotionLimits((-1,) * 6 + (0,), (1,) * 6 + (0.08,), (0.5,) * 7,
                           "fake-map-only", "fake-stop-only", 250_000_000, (("fake", "ready"),))
FAKE_TARGET = (0.25,) * 6 + (0.02,)


class FakeTransport:
    def __init__(self, clock=monotonic_ns):
        self.clock = clock
        self.packets = {}
        self.sent_targets = []
        self.stop_calls = 0

    def read_state(self):
        return self.packets

    def send_target(self, target, cancelled):
        if cancelled.is_set():
            return SendResult(False, (), "fake_cancelled")
        self.sent_targets.append(target)
        frame = TxFrame(self.clock(), 2, "00", "fake_ok")
        return SendResult(True, (frame,), "fake_ok")

    def stop(self):
        self.stop_calls += 1
        return StopResult(True, {"status": "fake_stopped", "positions": dict.fromkeys(AXES, 0)},
                          feedback_confirmed=True)


def sample(recorder, transport, seq):
    """Feed fake source rows in host-receive order."""
    now = recorder.gate.clock
    leader_ref = recorder.raw_can(role="leader", receive_ns=now(), can_id=1,
                                  payload_hex="00", direction="rx")
    recorder.leader(seq, now(), [leader_ref], FAKE_TARGET)
    transport.packets = {}
    for index, (group, size) in enumerate(GROUPS.items(), start=3):
        stamp = now()
        ref = recorder.raw_can(role="follower", receive_ns=stamp, can_id=index,
                               payload_hex="00", direction="rx")
        transport.packets[group] = FeedbackPacket(stamp, (0,) * size, ref, "fake", "ready")
    recorder.follower()
    for role in CAMERAS:
        recorder.frame(role, now())
    recorder.heartbeat(now())
