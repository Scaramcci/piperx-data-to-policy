"""Offline checks for the six-axis PiPER X preview."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scripts import check_c_rpc as rpc

if importlib.util.find_spec("mujoco"):
    from scripts import pi05_motion_sim as sim
else:
    sim = None


@unittest.skipIf(sim is None, "requires MuJoCo")
class MotionPreview(unittest.TestCase):
    def test_pairing_and_units(self):
        state = np.arange(7) * .1
        req = dict(pin=rpc.PIN, seq=1, observations=[dict(task=rpc.TASKS[1], state=state.tolist())])
        y = np.zeros((1, 50, 7))
        y[0, :, 0] = .3
        y[0, :, 6] = .04
        resp = dict(pin=rpc.PIN, id=rpc.digest(rpc.encode(req)), action_space="physical_absolute",
                    server_ms=1, state_normalized=[state.tolist()], normalized=y.tolist(), actions=y.tolist())
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/"request_1.json").write_bytes(rpc.encode(req))
            (folder/"response_1.json").write_bytes(rpc.encode(resp))
            start, targets, _ = sim.prediction(folder)
            np.testing.assert_equal(start, state[:6])
            np.testing.assert_equal(targets, y[0, :, :6])
            req["observations"][0]["task"] = rpc.TASKS[0]
            (folder/"request_1.json").write_bytes(rpc.encode(req))
            with self.assertRaisesRegex(ValueError, "wrong request"):
                sim.prediction(folder)

    @unittest.skipUnless(sim and sim.ASSET.is_dir(), "requires adjacent PiPER X description")
    def test_flange_hold_and_motion(self):
        model = sim.create_model()
        self.assertEqual((model.nq, model.nu), (6, 6))
        s = np.deg2rad([-4.467, 42.506, -44.168, 37.234, 3.695, -9.193])
        targets = np.tile(s, (50, 1))
        q, path = sim.simulate(model, s, targets)
        # Local SDK flange position in millimetres for this posture.
        self.assertLess(np.linalg.norm(path[0]*1000-[180.081, -16.348, 339.858]), 2.)
        np.testing.assert_allclose(q, np.tile(s, (51, 1)), atol=1e-8)
        targets[:, 0] += .01
        moved, trace = sim.simulate(model, s, targets)
        np.testing.assert_allclose(moved[-1], targets[-1], atol=1e-5)
        self.assertGreater(np.linalg.norm(trace[-1]-trace[0]), .001)
