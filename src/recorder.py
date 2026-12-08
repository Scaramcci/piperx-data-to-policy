"""Append-only episode recorder for the DATA_SPEC raw contract."""

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from src.hardware_adapter import AXES, CAMERAS, UNITS, MotionGate, Permit, assemble_state, named, vector

LOGS = {
    "leader_targets.jsonl": "host_receive_ns",
    "commands.jsonl": "host_send_start_ns",
    "follower_state.jsonl": "host_receive_ns",
    "raw_can.jsonl": "host_receive_ns",
    "events.jsonl": "host_ns",
}
FRAME_FIELDS = (
    "frame_id", "device_timestamp", "device_clock_id", "host_receive_ns",
    "host_clock_id", "video_index", "valid", "error",
)
META_FIELDS = (
    "episode_id", "session_id", "operator_id", "task_id", "instruction_id", "instruction_text",
    "target_object_id", "target_id", "layout_id", "split_role", "control_version", "schema_version",
)
SOURCES = ("expert", "policy", "human_correction", "reset")
HOST_CLOCK = "host_monotonic"


def _now_utc():
    return datetime.now(timezone.utc).isoformat()


def _json_text(data) -> str:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n"


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _frame_count(path: Path) -> int:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path.resolve())],
        capture_output=True, check=True, timeout=30, text=True,
    )
    if result.stderr:
        raise ValueError(f"{path.name} decode reports errors")
    return int(result.stdout.strip())


class Recorder:
    """Single writer. Watchdog never depends on log I/O or on this thread."""

    def __init__(self, root: Path, meta: dict, config: dict, gate: MotionGate):
        if any(not isinstance(meta.get(key), str) or not meta[key].strip() for key in META_FIELDS):
            raise ValueError("incomplete episode metadata")
        if meta["split_role"] not in ("train_demo", "val_demo", "dev_rollout", "final_rollout"):
            raise ValueError("unknown split_role")
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", meta[key])
               for key in ("session_id", "episode_id")):
            raise ValueError("unsafe session or episode ID")
        # Validate before taking ownership of the staging directory.
        config_text = _json_text(config)
        _json_text(meta)
        parent = root / meta["session_id"]
        parent.mkdir(parents=True, exist_ok=True)
        self.final_dir = parent / meta["episode_id"]
        self.partial_dir = parent / f".{meta['episode_id']}.partial"
        self.partial_dir.mkdir(exist_ok=False)
        if self.final_dir.exists() or self.final_dir.is_symlink():
            self.partial_dir.rmdir()
            raise FileExistsError(self.final_dir)
        self.gate = gate
        self.meta = {**meta, "parent_episode_id": meta.get("parent_episode_id"),
                     "config_hash": hashlib.sha256(config_text.encode("utf-8")).hexdigest(),
                     "start": _now_utc(), "clock_origin_ns": self.gate.clock(),
                     "host_clock_id": HOST_CLOCK, "dry_run": gate.dry_run,
                     "control_source": None, "outcome": None, "integrity": "incomplete"}
        self.phase = "PREPARE"
        self.source = "expert"
        self.state = {}
        self.log_seq = dict.fromkeys(LOGS, 0)
        self.frame_seq = dict.fromkeys(CAMERAS, 0)
        self.video_seq = dict.fromkeys(CAMERAS, 0)
        self.errors = []
        self.reason = None
        self._prepared = False
        # The context manager will handle setup exceptions, including partial setup.
        self.config_text = config_text

    def __enter__(self):
        try:
            self._atomic_json("meta.json", self.meta)
            (self.partial_dir / "resolved_config.json").write_text(self.config_text, encoding="utf-8")
            for filename in LOGS:
                (self.partial_dir / filename).touch(exist_ok=False)
            for role in CAMERAS:
                with (self.partial_dir / f"{role}_frames.csv").open("x", encoding="utf-8", newline="") as handle:
                    csv.DictWriter(handle, FRAME_FIELDS).writeheader()
            self.event("prepare")
            self._prepared = True
        except BaseException as exc:
            self.__exit__(type(exc), exc, exc.__traceback__)
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc is not None:
            reason = "process_exit" if isinstance(exc, (KeyboardInterrupt, SystemExit)) else "recorder_error"
            self._fail(reason, error=repr(exc))
        if self.phase != "SEALED":
            self.finish()
        return False

    def _ensure_open(self):
        if self.phase not in ("PREPARE", "RECORDING"):
            raise RuntimeError(f"episode is {self.phase}")

    def _atomic_json(self, filename: str, data: dict):
        temp = self.partial_dir / f".{filename}.tmp"
        with temp.open("w", encoding="utf-8") as handle:
            handle.write(_json_text(data))
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(self.partial_dir / filename)

    def _append(self, filename: str, row: dict):
        data = _json_text(row)
        try:
            with (self.partial_dir / filename).open("a", encoding="utf-8") as handle:
                handle.write(data)
        except OSError as exc:
            self._fail("disk_write_failed", file=filename, error=repr(exc))
            raise
        self.log_seq[filename] += 1

    def event(self, kind: str, **fields):
        self._append("events.jsonl", {**fields, "event": kind, "host_ns": self.gate.clock()})

    def _fail(self, reason: str, **details):
        self.gate.trip(reason)
        self.reason = self.reason or self.gate.fault["reason"]
        if details:
            self.errors.append({"reason": reason, **details})

    def start(self):
        if self.phase != "PREPARE":
            raise RuntimeError(f"cannot start from {self.phase}")
        self.gate.start_recording()
        self.phase = "RECORDING"
        self.event("task_start", control_source=self.source)

    def arm(self, permit: Permit):
        self.gate.arm(permit, self.meta["session_id"], self.meta["episode_id"], self.state,
                      recording=self.phase == "RECORDING")
        self.event("permit_granted", permit=asdict(permit))

    def control_source(self, source: str):
        self._ensure_open()
        if source not in SOURCES:
            raise ValueError("unknown control source")
        if source != self.source:
            kind = "takeover" if source == "human_correction" else (
                "return_to_policy" if self.source == "human_correction" and source == "policy"
                else "control_source_changed"
            )
            if self.phase == "RECORDING":
                self._fail("human_takeover" if source == "human_correction" else "control_source_change")
            self.event(kind, previous=self.source, control_source=source)
            self.source = source

    def raw_can(self, *, role, receive_ns, can_id, payload_hex, direction, send_result=None) -> str:
        self._ensure_open()
        if role not in ("leader", "follower") or direction not in ("rx", "tx"):
            raise ValueError("invalid CAN role or direction")
        seq = self.log_seq["raw_can.jsonl"]
        self._append("raw_can.jsonl", {"raw_seq": seq, "role": role, "host_receive_ns": receive_ns,
                                      "can_id": can_id, "payload_hex": payload_hex,
                                      "direction": direction, "send_result": send_result})
        return f"raw_can.jsonl#{seq}"

    def heartbeat(self, receive_ns: int) -> None:
        self._ensure_open()
        self.gate.observe("link", receive_ns)

    def leader(self, source_seq: int, receive_ns: int, raw_refs: list[str], values):
        self._ensure_open()
        try:
            target = vector(values)
            if not raw_refs:
                raise ValueError("leader raw CAN reference missing")
            self.gate.observe("leader", receive_ns)
        except (ValueError, TypeError) as exc:
            self._fail("invalid_leader_target", error=str(exc))
            self._append("leader_targets.jsonl", {"source_seq": source_seq, "host_receive_ns": receive_ns,
                         "raw_can_refs": raw_refs, "target": None, "units": named(UNITS),
                         "valid": False, "error": str(exc)})
            raise
        self._append("leader_targets.jsonl", {"source_seq": source_seq, "host_receive_ns": receive_ns,
                     "raw_can_refs": raw_refs, "target": named(target), "units": named(UNITS), "valid": True})
        return target

    def follower(self):
        self._ensure_open()
        try:
            packets = self.gate.transport.read_state()
            snapshot = assemble_state(packets, self.gate.clock(),
                                      self.gate.timing.max_age_ns["follower"], self.gate.timing.max_span_ns)
            if not self.gate.dry_run and self.gate.limits is not None:
                self.gate.limits.verify_state(snapshot)
            self.gate.observe("follower", min(snapshot["packet_receive_ns"].values()))
        except Exception as exc:
            self._fail("invalid_follower_state", error=str(exc))
            self._append("follower_state.jsonl", {"state_seq": self.log_seq["follower_state.jsonl"],
                         "host_receive_ns": None, "valid": False, "error": str(exc)})
            raise
        self.state = snapshot
        self._append("follower_state.jsonl", {**snapshot, "state_seq": self.log_seq["follower_state.jsonl"],
                     "units": named(UNITS)})
        return snapshot

    def frame(self, role: str, receive_ns: int, *, device_timestamp=None, device_clock_id=None, error=None):
        """Call after a frame is committed to that role's encoder, or with an error on loss."""
        self._ensure_open()
        index = self.video_seq[role]
        if error is not None:
            self._fail(f"camera_{role}_error", error=error)
        else:
            self.gate.observe(role, receive_ns)
        row = dict(frame_id=self.frame_seq[role], device_timestamp=device_timestamp if device_timestamp is not None else "null",
                   device_clock_id=device_clock_id or "null", host_receive_ns=receive_ns,
                   host_clock_id=HOST_CLOCK, video_index=index if error is None else "null",
                   valid=error is None, error=error or "")
        try:
            with (self.partial_dir / f"{role}_frames.csv").open("a", encoding="utf-8", newline="") as handle:
                csv.DictWriter(handle, FRAME_FIELDS).writerow(row)
        except OSError as exc:
            self._fail("disk_write_failed", file=f"{role}_frames.csv", error=repr(exc))
            raise
        self.frame_seq[role] += 1
        if error is None:
            self.video_seq[role] += 1

    def asset(self, filename: str, source: Path):
        self._ensure_open()
        if filename not in ("fixed.mp4", "wrist.mp4", "before.jpg", "after.jpg"):
            raise ValueError("unknown asset")
        try:
            with source.open("rb") as original, (self.partial_dir / filename).open("xb") as dest:
                shutil.copyfileobj(original, dest)
        except OSError as exc:
            self._fail("asset_write_failed", file=filename, error=repr(exc))
            raise

    def command(self, values) -> dict:
        if self.phase != "RECORDING":
            raise RuntimeError("command requires RECORDING")
        seq = self.log_seq["commands.jsonl"]
        row = {"command_seq": seq, "host_send_start_ns": None, "host_send_end_ns": None,
               "intended_target": None, "limited_target": None, "units": named(UNITS),
               "sent": False, "protocol_payload": None, "send_result": None,
               "control_source": self.source, "request_id": None, "chunk_index": None}
        try:
            target = vector(values)
        except (ValueError, TypeError) as exc:
            self._fail("invalid_command", error=str(exc))
            row["send_result"] = "invalid_target"
            self._append("commands.jsonl", row)
            return row
        row["intended_target"] = named(target)
        if self.gate.dry_run:
            row["send_result"] = "dry_run"
        elif not self.gate.queue(target) or (claimed := self.gate.claim()) is None:
            row["send_result"] = "no_active_permit"
        else:
            limited, cancelled = claimed
            row["limited_target"] = named(limited)
            # Write intent before transport I/O so an interrupted call is detectable.
            self.event("send_intent", command_seq=seq, **{
                key: row[key] for key in ("intended_target", "limited_target", "control_source")})
            self.gate.check()
            if cancelled.is_set():
                row["send_result"] = "cancelled_before_send"
            else:
                start_ns = self.gate.clock()
                row["host_send_start_ns"] = start_ns
                try:
                    result = self.gate.transport.send_target(limited, cancelled)
                    row["sent"] = True if result.ok else (None if result.frames else False)
                    row["send_result"] = {"ok": result.ok, "detail": result.detail}
                    row["protocol_payload"] = [asdict(frame) for frame in result.frames]
                except Exception as exc:
                    row["sent"] = None
                    row["send_result"] = {"ok": False, "error": repr(exc)}
                row["host_send_end_ns"] = self.gate.clock()
                if row["sent"]:
                    self.gate.sent(limited, start_ns)
                else:
                    self._fail("send_failed")
        self._append("commands.jsonl", row)
        for frame in row["protocol_payload"] or ():
            self.raw_can(role="follower", receive_ns=frame["host_ns"], can_id=frame["can_id"],
                         payload_hex=frame["payload_hex"], direction="tx", send_result=frame["send_result"])
        return row

    def finish(self, outcome: str = "uncertain") -> Path:
        if self.phase == "SEALED":
            return self.final_dir
        if outcome not in ("success", "failure", "uncertain", "aborted"):
            self._fail("invalid_outcome")
        if outcome == "aborted":
            self._fail("operator_abort")
        if self.phase == "PREPARE":
            self._fail("not_ready")
        stop = self.gate.close("episode_end")
        if stop["trigger"] != "episode_end":
            self.reason = self.reason or stop["trigger"]
        if stop["called"] and not (stop["ok"] and stop["feedback_confirmed"] and stop["within_timeout"]):
            self.reason = self.reason or "stop_unconfirmed"
        self.phase = "ABORTED" if self.reason else "ENDING"
        try:
            self.event("stop", **{key: value for key, value in stop.items() if key != "host_ns"},
                       trigger_host_ns=stop.get("host_ns"))
            self.event("abort" if self.reason else "task_end", reason=self.reason)
        except OSError:
            self.phase = "ABORTED"
        files, issues = self._inspect()
        self.meta.update(end=_now_utc(), outcome="aborted" if self.reason else outcome,
                         abort_reason=self.reason, integrity="incomplete" if issues else "complete",
                         files=files, control_source=self.source)
        completion = {"phase": "SEALED", "terminal_phase": self.phase, "outcome": self.meta["outcome"],
                      "integrity": self.meta["integrity"], "abort_reason": self.reason,
                      "issues": issues, "errors": self.errors, "stop": stop, "files": files}
        # On permanent write failure, the partial directory remains recoverable and reserved.
        self._atomic_json("meta.json", self.meta)
        self._atomic_json("completion.json", completion)
        if self.final_dir.exists() or self.final_dir.is_symlink():
            raise FileExistsError(self.final_dir)
        self.partial_dir.rename(self.final_dir)
        self.phase = "SEALED"
        return self.final_dir

    def _inspect(self):
        issues, files = [], {}
        if not self._prepared:
            issues.append("recorder setup failed")
        if self.errors:
            issues.append("recording errors present")
        for filename, key in LOGS.items():
            try:
                rows = _log_rows(self.partial_dir / filename, key)
                files[filename] = rows
                if rows["rows"] != self.log_seq[filename]:
                    issues.append(f"{filename}: row count mismatch")
            except (OSError, ValueError, TypeError, KeyError) as exc:
                issues.append(f"{filename}: {exc}")
        for role in CAMERAS:
            frames = f"{role}_frames.csv"
            video = f"{role}.mp4"
            try:
                files[frames], valid = _frame_rows(self.partial_dir / frames)
                videos = self.partial_dir / video
                count = _frame_count(videos)
                files[video] = _file_info(videos) | {"rows": count}
                if (count == 0 or count != valid or valid != self.video_seq[role]
                        or files[frames]["rows"] != self.frame_seq[role]):
                    issues.append(f"{role}: video/index mismatch")
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
                issues.append(f"{role}: video/index unavailable ({exc})")
        for filename in ("before.jpg", "after.jpg", "resolved_config.json"):
            try:
                file = self.partial_dir / filename
                files[filename] = _file_info(file)
                if not files[filename]["bytes"]:
                    issues.append(f"{filename}: empty")
            except OSError as exc:
                issues.append(f"{filename}: {exc}")
        if any(not files.get(filename, {}).get("rows")
               for filename in ("leader_targets.jsonl", "follower_state.jsonl", "raw_can.jsonl", "commands.jsonl")):
            issues.append("missing required stream rows")
        return files, issues


def _file_info(path: Path) -> dict:
    return {"bytes": path.stat().st_size, "sha256": _sha256(path)}


def _log_rows(path: Path, timestamp_key: str) -> dict:
    count = 0
    first = last = None
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            stamp = row[timestamp_key]
            if stamp is not None:
                first = stamp if first is None else first
                last = stamp
            count += 1
    return _file_info(path) | {"rows": count, "first_host_ns": first, "last_host_ns": last}


def _frame_rows(path: Path) -> tuple[dict, int]:
    count = valid = 0
    first = last = None
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != list(FRAME_FIELDS):
            raise ValueError("invalid frame CSV columns")
        for row in reader:
            stamp = int(row["host_receive_ns"])
            first = stamp if first is None else first
            if int(row["frame_id"]) != count or (last is not None and stamp <= last):
                raise ValueError("non-monotonic frame index or time")
            last = stamp
            if row["valid"] == "True":
                if int(row["video_index"]) != valid:
                    raise ValueError("non-contiguous video index")
                valid += 1
            count += 1
    return _file_info(path) | {"rows": count, "first_host_ns": first, "last_host_ns": last}, valid
