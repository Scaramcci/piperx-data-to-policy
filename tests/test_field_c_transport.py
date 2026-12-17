import unittest
import zlib
import numpy as np

from scripts.field_c_transport import SIZE, pack, unpack


class TransportTest(unittest.TestCase):
    def test_preserve_bilinear_pixels(self):
        import torch
        from torch.nn.functional import interpolate
        pair = np.random.default_rng(0).integers(256,size=(480,1280,3),dtype=np.uint8)
        original = np.stack(np.hsplit(pair,2))
        restored = np.stack([unpack(payload) for payload in pack(pair)])

        def resize(images):
            x=torch.from_numpy(images).float().permute(0,3,1,2)/255
            return interpolate(x,(168,224),mode="bilinear",align_corners=False)

        self.assertTrue(torch.equal(resize(original),resize(restored)))

    def test_corrupted_input(self):
        for invalid in [zlib.compress(bytes(SIZE-1)), zlib.compress(bytes(SIZE+1)),
                        zlib.compress(bytes(SIZE))+b'x']:
            with self.assertRaises(ValueError):
                unpack(invalid)
