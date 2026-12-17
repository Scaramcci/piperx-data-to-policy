"""No hardware imports. Exercise dual video, source PNGs, and interrupted capture."""
import csv
import json
from pathlib import Path
import tempfile
import time
import unittest

import numpy as np
from PIL import Image

try:
    import av
except ImportError:
    av = None


class Camera:
    def __init__(self, color):
        self.sample = np.full((480, 640, 3), color, np.uint8)
        self.index = 0

    def get(self):
        time.sleep(.015)
        self.index += 1
        return self.sample, None, 1000000000+self.index*33333333+int(self.sample[0,0,0])*1000


@unittest.skipUnless(av, "use .venv-piperx for PyAV")
class Recording(unittest.TestCase):
    def test_continuous_during_inference_and_interrupt(self):
        from scripts.pi05_record import RunRecorder
        cams = {"cam_wrist":Camera([0, 0, 255]), "cam_third":Camera([255, 0, 0])}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaises(KeyboardInterrupt):
                with RunRecorder(folder, "blue", 25) as rec:
                    rec.start(cams, 30)
                    first = rec.read()
                    rec.observation(1, [first[k].tobytes() for k in ("cam_third","cam_wrist")])
                    time.sleep(.23)
                    rec.read()
                    raise KeyboardInterrupt
            status = json.loads((folder/"recording.json").read_text())
            self.assertFalse(status["errors"])
            self.assertGreater(status["command_capture_indices"][1], 1)
            self.assertEqual(status["prediction_capture_indices"]["1"], status["command_capture_indices"][0])
            with (folder/"frames.csv").open() as fh:
                frames = list(csv.DictReader(fh))
            self.assertEqual(len(frames), status["captured_pairs"])
            self.assertEqual(float(frames[0]["skew_ms"]), .255)
            for name, channel in (("fixed", 0), ("wrist", 2)):
                with av.open(str(folder/f"{name}.mp4")) as video:
                    decoded = list(video.decode(video=0))
                    self.assertEqual(len(decoded), len(frames))
                    self.assertEqual([round(x.time*1000) for x in decoded],
                                     [int(x["pts_ms"]) for x in frames])
                    self.assertGreater(decoded[0].to_ndarray(format="rgb24")[0,0,channel], 240)
            with Image.open(folder/"pair_1.png") as im:
                np.testing.assert_array_equal(np.asarray(im), np.hstack([first["cam_third"],first["cam_wrist"]]))

    def test_read_error(self):
        from scripts.pi05_record import RunRecorder
        class Broken:
            def get(self):
                raise RuntimeError("camera disconnected")
        with tempfile.TemporaryDirectory() as tmp:
            with RunRecorder(Path(tmp), "yellow", 25) as rec:
                rec.start({"cam_wrist":Broken()},30)
                with self.assertRaisesRegex(RuntimeError,"camera disconnected"):
                    rec.read()
            self.assertIn("camera disconnected", rec.errors)
