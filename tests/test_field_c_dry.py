import unittest

import numpy as np

from scripts.field_c_dry import decode


class ReadOnlyFeedback(unittest.TestCase):
    def setUp(self):
        self.frames = {0x2a5: bytes.fromhex("ffffee8d0000a60a"),
                       0x2a6: bytes.fromhex("ffff537800009172"),
                       0x2a7: bytes.fromhex("00000e6fffffdc17"),
                       0x2a8: bytes.fromhex("0000012cff4f4000")}

    def test_follower_feedback(self):
        q = decode(self.frames)
        np.testing.assert_allclose(np.rad2deg(q[:6]), [-4.467, 42.506, -44.168, 37.234, 3.695, -9.193],
                                   rtol=0, atol=0.00001)
        self.assertAlmostEqual(q[6], 0.0003)

    def test_width_required(self):
        self.frames[0x2a8] = bytes.fromhex("0000012cff4f4001")
        with self.assertRaises(ValueError):
            decode(self.frames)
