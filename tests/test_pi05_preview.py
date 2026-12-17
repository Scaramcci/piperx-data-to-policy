"""Exercise prompt selection and saved observations without cameras or CAN."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image

from scripts import check_c_rpc as rpc
from scripts.field_c_dry import saved_pair, selected_tasks


class Preview(unittest.TestCase):
    def test_prompts(self):
        for flag, name in zip('ryb', ('red', 'yellow', 'blue')):
            expected = f"Pick up the {name} milk carton and place it in the tray."
            self.assertEqual(selected_tasks(flag), [expected]*3)
        self.assertEqual(selected_tasks('all'), [selected_tasks(x)[0] for x in 'ryb'])

    def test_saved_camera_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            parts = [np.full(rpc.RGB, level, np.uint8) for level in (30, 60)]
            Image.fromarray(np.hstack(parts)).save(folder/'pair_1.png')
            obs = {k:dict(sha256=rpc.digest(im.tobytes())) for k,im in zip(rpc.VIEWS, parts)}
            obs['task']=rpc.TASKS[0]
            (folder/'request_1.json').write_bytes(rpc.encode(dict(pin=rpc.PIN, observations=[obs])))
            row, raw=saved_pair(folder)
            self.assertEqual(row['source'],'saved_field_replay')
            self.assertEqual(raw,b''.join(part.tobytes() for part in parts))
            Image.fromarray(np.hstack(parts[::-1])).save(folder/'pair_1.png')
            with self.assertRaises(ValueError):
                saved_pair(folder)

    def test_usage(self):
        script=Path(__file__).resolve().parents[1]/'scripts/pi05_preview.sh'
        for args in ([], ['r','--execute'], ['--live'], ['red','yellow'],['all','--replay','extra']):
            r=subprocess.run(['bash',str(script),*args],capture_output=True,timeout=3)
            self.assertEqual(r.returncode,2)
