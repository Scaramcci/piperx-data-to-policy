"""Continuous local dual RGB recording using the two existing Teleop cameras."""
import csv
from contextlib import ExitStack
from fractions import Fraction
import json
from queue import Full, Queue
import sys
from threading import Condition, Event, Thread

import av
import numpy as np
from PIL import Image


CLOCK = Fraction(1, 1000)


class RunRecorder:
    """One reader owns both cameras after RUN. Encoding never blocks the reader."""

    def __init__(self, folder, task, action_steps):
        self.folder = folder
        self.task = task
        self.action_steps = action_steps
        self.started = False
        self.condition = Condition()
        self.stopping = Event()
        self.latest = None
        self.camera_error = None
        self.jobs = Queue(maxsize=32)
        self.captured = self.dropped = self.encoded = 0
        self.max_skew_ms = 0.
        self.errors = []
        self.observations = {}
        self.commands = []
        self.worker = Thread(target=self._write, name="video-encoder", daemon=True)

    def __enter__(self):
        self.worker.start()
        return self

    def _warn(self, reason):
        self.errors.append(str(reason))
        print("录制异常", reason, file=sys.stderr, flush=True)

    def observation(self, seq, images):
        # Preserve the exact model inputs, including the pre-RUN observation.
        source = self.commands[-1] if self.commands else None
        self.observations[seq] = source
        try:
            self.jobs.put_nowait(("png", seq, images))
        except Full:
            self._warn(f"未保存 pair_{seq}.png")

    def start(self, cameras, fps):
        self.fps = fps
        self.reader = Thread(target=self._capture, args=(cameras,), name="video-pair", daemon=True)
        self.reader.start()
        self.started = True

    def _capture(self, cameras):
        try:
            while not self.stopping.is_set():
                wrist, _, tw = cameras["cam_wrist"].get()
                fixed, _, tf = cameras["cam_third"].get()
                if self.stopping.is_set():
                    return
                index = self.captured
                self.captured += 1
                with self.condition:
                    self.latest = (index, fixed, wrist)
                    self.condition.notify()
                try:
                    self.jobs.put_nowait(("pair", index, (tf, tw, fixed, wrist)))
                except Full:
                    self.dropped += 1
        except Exception as exc:
            with self.condition:
                self.camera_error = exc
                self.condition.notify_all()

    def read(self):
        with self.condition:
            self.condition.wait_for(lambda: self.camera_error is not None or self.latest is not None)
            if self.camera_error is not None:
                raise self.camera_error
            index, fixed, wrist = self.latest
            self.latest = None
        self.commands.append(index)
        return dict(cam_third=fixed, cam_wrist=wrist)

    def stop_capture(self):
        if self.started:
            self.stopping.set()
            self.reader.join()
            self.started = False

    def _write(self):
        try:
            with ExitStack() as stack:
                self._encode(stack)
        except Exception as exc:
            self._warn(exc)

    def _encode(self, stack):
        videos = []
        last_pts = -1
        while True:
            job = self.jobs.get()
            if job is None:
                break
            kind, index, data = job
            if kind == "png":
                try:
                    pair = np.hstack([np.frombuffer(x, np.uint8).reshape(480, 640, 3) for x in data])
                    Image.fromarray(pair).save(self.folder/f"pair_{index}.png", compress_level=1)
                except Exception as exc:
                    self._warn(exc)
                continue
            tf, tw, fixed, wrist = data
            if not videos:
                origin = max(tf, tw)
                handle = stack.enter_context((self.folder/"frames.csv").open("x", newline=""))
                writer = csv.writer(handle)
                writer.writerow(["video_index", "capture_index", "pts_ms", "fixed_receive_ns",
                                 "wrist_receive_ns", "skew_ms"])
                for name in ("fixed", "wrist"):
                    container = stack.enter_context(av.open(str(self.folder/f"{name}.mp4"), "w"))
                    stream = container.add_stream("libx264", rate=self.fps)
                    stream.width, stream.height = fixed.shape[1], fixed.shape[0]
                    stream.pix_fmt = "yuv420p"
                    stream.time_base = stream.codec_context.time_base = CLOCK
                    stream.codec_context.thread_count = 2
                    stream.options = {"crf": "18", "preset": "veryfast", "tune": "zerolatency"}
                    videos.append((container, stream))
            pts = max(last_pts + 1, round((max(tf, tw) - origin)/1e6))
            last_pts = pts
            for (container, stream), image in zip(videos, (fixed, wrist), strict=True):
                frame = av.VideoFrame.from_ndarray(image, format="rgb24")
                frame.pts, frame.time_base = pts, CLOCK
                for packet in stream.encode(frame):
                    container.mux(packet)
            skew = abs(tf-tw)/1e6
            self.max_skew_ms = max(self.max_skew_ms, skew)
            writer.writerow([self.encoded, index, pts, tf, tw, skew])
            self.encoded += 1
            if self.encoded % self.fps == 0:
                handle.flush()
        for container, stream in videos:
            for packet in stream.encode():
                container.mux(packet)

    def __exit__(self, *_):
        self.stop_capture()
        while self.worker.is_alive():
            try:
                self.jobs.put(None, timeout=.2)
                break
            except Full:
                continue
        self.worker.join()
        if self.camera_error is not None:
            self._warn(self.camera_error)
        if self.captured != self.encoded:
            self._warn(f"采集 {self.captured} 对，编码 {self.encoded} 对")
        result = dict(task=self.task, action_steps=self.action_steps, nominal_fps=getattr(self,"fps",None),
                      captured_pairs=self.captured, written_pairs=self.encoded, queue_drops=self.dropped,
                      max_receive_skew_ms=self.max_skew_ms, errors=self.errors,
                      command_capture_indices=self.commands, prediction_capture_indices=self.observations)
        try:
            (self.folder/"recording.json").write_text(json.dumps(result, indent=2)+"\n")
        except OSError as exc:
            self._warn(exc)
        print(f"双视角录像已写入 {self.encoded} 对，异常 {len(self.errors)} 项。目录 {self.folder}")
