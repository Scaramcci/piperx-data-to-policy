import importlib.util
import struct
import unittest

available = all(importlib.util.find_spec(name) for name in ("numpy", "pyarrow"))
if available:
    import numpy as np
    import pyarrow as pa
    from scripts.audit_pi05_release import decode_tx, stratify


@unittest.skipUnless(available, "Requires the PiperX data environment")
class ReleaseAudit(unittest.TestCase):
    def setUp(self):
        self.entries = [
            dict(parent_id=f"run_{i//60}/{i%60}", episode_index=i, target_color=i//60,
                 observed_layout=(i%60)//10)
            for i in range(180)
        ]

    def test_reproducible_balanced(self):
        selected = stratify(self.entries, 20261215)
        self.assertEqual(len(set(selected)), 90)
        self.assertEqual(selected, stratify(reversed(self.entries), 20261215))
        for cell in range(18):
            self.assertEqual(sum(i//10==cell for i in selected), 5)

    def test_invalid_sources(self):
        with self.assertRaisesRegex(ValueError, "coverage"):
            stratify(self.entries[:-1], 0)
        self.entries[-1]["parent_id"] = self.entries[0]["parent_id"]
        with self.assertRaisesRegex(ValueError, "duplicate parent"):
            stratify(self.entries, 0)

    def test_signed_tx_units(self):
        table = pa.table({code:[struct.pack(">ii",a,b)] for code,a,b in (
            ("0x155",90000,-90000),("0x156",-1000,2000),("0x157",0,-180000),("0x159",-200,9999))})
        np.testing.assert_allclose(decode_tx(table)[0], [np.pi/2,-np.pi/2,-np.pi/180,np.pi/90,0,-np.pi,-.0002])
