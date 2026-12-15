import importlib.util
from pathlib import Path
import sys
import unittest

available=all(importlib.util.find_spec(name) for name in ("numpy","pyarrow","cv2"))
if available:
    import numpy as np
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
    try:
        from milk_quality import choose, features
    finally:
        sys.path.pop(0)


@unittest.skipUnless(available,"Requires the data environment")
class MilkQualityTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(episode=i, color=i//60, layout=i//10%6, parent=f"session/{i:03d}",
                          frames=300, review=False, cost=i%10) for i in range(180)]
        self.a = {i for i in range(180) if i%10>=5}

    def test_balanced_and_deterministic(self):
        ids, coverage = choose(self.rows, self.a)
        self.assertEqual(ids, [i for i in range(180) if i%10<5])
        self.assertEqual(len(coverage),18)
        self.assertEqual(ids,choose(self.rows[::-1],self.a)[0])

    def test_exclude_alert_and_refuse_underfilled(self):
        self.rows[0]["review"]=True
        self.assertNotIn(0,choose(self.rows,self.a)[0])
        for r in self.rows[:6]:
            r["review"]=True
        with self.assertRaisesRegex(ValueError,"insufficient"):
            choose(self.rows,self.a)

    def test_retry_before_release(self):
        q=np.zeros((100,7))
        q[:,6]=.042
        q[:20,6]=.060
        q[80:,6]=.051
        self.assertFalse(features(q,80)[1])
        q[40:55,6]=.055
        self.assertTrue(features(q,80)[1])
