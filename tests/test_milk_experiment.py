import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.verify_milk_run import check_run, sha


class CheckpointGate(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.root = root
        self.args = SimpleNamespace(run=root, logs=root, source=root, config=root/"config",
                                    tokenizer=root/"tokenizer", data=root, group="C", preflight=True)
        for name in ("SHA256SUMS", "tokenizer", "stats.json", "train_milk_pi05.py", "pi05_data.py", "opt"):
            (root/name).write_text(name)
        self.save("config",dict(seed=42,base_sha256="base",release_manifest_sha256=sha(root/"SHA256SUMS"),
                                tokenizer_sha256=sha(root/"tokenizer"),pi05=dict(steps=6000,candidates=[2000,4000,6000])))
        cache = dict(dataset=sha(root/"SHA256SUMS"),stats=sha(root/"stats.json"),
                     tokenizer=sha(root/"tokenizer"),mapping=sha(root/"pi05_data.py"))
        self.save("plan.json",dict(group="C",cache=cache,base="base",seed=42,script=sha(root/"train_milk_pi05.py"),
                                   steps=6000,batch=16,micro=4,lr=2.5e-5,horizon=50,train_expert_only=True))
        folder = root/"step_000010"
        folder.mkdir()
        (folder/"expert.safetensors").write_text("expert")
        marker = dict(folder=folder.name, step=10, expert=sha(folder/"expert.safetensors"),
                      optimizer_path="opt",optimizer_sha=sha(root/"opt"))
        self.save("latest.json",marker)
        self.save("step_000010/checksums.json",marker)
        self.save("cold_start.log",dict(event="update",step=10,loss=.2,grad=.1,dim=[.1]*7,lr=.01))
        (root/"resume.log").write_text("")

    def save(self,name,obj):
        (self.root/name).write_text(json.dumps(obj))

    def test_partial_checkpoint_is_not_completion(self):
        self.assertEqual(check_run(self.args)[1]["step"],10)
        self.args.preflight = False
        self.save("finished.json",dict(step=6000))
        self.save("progress.json",dict(step=6000))
        with self.assertRaisesRegex(ValueError, "incomplete run"):
            check_run(self.args)

    def test_invalid_loss(self):
        self.save("cold_start.log",dict(event="update",step=10,loss=float("nan"),grad=.1,dim=[.1]*7,lr=.01))
        with self.assertRaisesRegex(ValueError, "invalid metrics"):
            check_run(self.args)

    def test_mismatch(self):
        for name in ("step_000010/expert.safetensors", "opt", "stats.json", "pi05_data.py", "tokenizer"):
            with self.subTest(name=name):
                path = self.root/name
                old = path.read_bytes()
                path.write_bytes(b"corrupt")
                with self.assertRaises(ValueError):
                    check_run(self.args)
                path.write_bytes(old)
