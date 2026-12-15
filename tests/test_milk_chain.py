"""Exercise the real shell queue on tiny fixtures, without a GPU or robot."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


@unittest.skipUnless(sys.version_info >= (3, 11) and shutil.which("flock") and shutil.which("timeout"),
                     "Requires Python 3.11+, flock, and timeout")
class ChainTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.p = self.root/"project"
        self.script = Path(__file__).resolve().parents[1]/"scripts/run_milk_bd.sh"
        self.b = self.p/"outputs/P5-03/B_20261215"
        self.k = self.p/"outputs/P5-04/20261215"
        self.j = self.p/"outputs/P5-03/20261215"

        def write(path, data):
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(data if isinstance(data,str) else json.dumps(data))
            return hashlib.sha256(path.read_bytes()).hexdigest()

        self.write = write
        write(self.root/"pi05-shared/activate.sh","")
        write(self.p/".envs/lerobot-cu128-t28/bin/activate","")
        write(self.p/"outputs/P5-02/20261215/gpu.lock","")
        write(self.root/"cache/complete.json",dict(dataset="v1"))
        for group in "AC":
            write(self.j/f"verified_{group}.json",dict(group=group,step=6000,passed=True))
        ref=dict(episodes=90,frames=26394,windows=183,starts=96000,cache=dict(group="B",dataset="v1"))
        h=write(self.b/"inputs_B.json",ref)
        write(self.b/"frozen.sha256",h+"  inputs_B.json\n")
        write(self.b/"probe/probe.json",dict(cache=ref["cache"],chosen=dict(batch=4),restored_max_error=0))
        write(self.p/"checkpoints/B_20261215/finished.json",dict(step=6000))
        write(self.p/"checkpoints/B_20261215/latest.json",dict(step=6000))
        write(self.b/"scripts/verify_milk_run.py", """import pathlib,sys,json
pathlib.Path(sys.argv[sys.argv.index('--report')+1]).write_text(json.dumps(dict(group='B',passed=True,step=6000)))
""")
        script=write(self.k/"train_milk_act.py", """import hashlib,pathlib,sys,json
root=pathlib.Path(sys.argv[sys.argv.index('--out')+1])
root.mkdir()
(root/'step_006000.safetensors').write_bytes(b'fixture')
(root/'finished.json').write_text(json.dumps(dict(step=6000,sha256=hashlib.sha256(b'fixture').hexdigest(),
        max_reload_error=0,max_pair_joint_delta_rad=[1,1,1])))
""")
        backbone=write(self.k/"torch/hub/checkpoints/resnet18-f37072fd.pth","fixture")
        write(self.k/"probe/plan.json",dict(release="v1",script=script,backbone=backbone))
        h=write(self.k/"probe/step_000010.safetensors","fixture")
        write(self.k/"probe/finished.json",dict(step=10,sha256=h,max_reload_error=0,max_pair_joint_delta_rad=[1,1,1]))
        # Simulate the allocation's start so the archived test also runs after its deadline.
        write(self.root/"bin/date",'#!/bin/bash\nif [[ $1 == +%s ]]; then echo 1797300000; else /bin/date "$@"; fi\n')
        (self.root/"bin/date").chmod(0o700)
        (self.root/"bin/python").symlink_to(sys.executable)

    def run_queue(self):
        env=dict(os.environ,PATH=f"{self.root}/bin:"+os.environ["PATH"],
                 PIPERX_CACHE=str(self.root/"cache"),PIPERX_DEADLINE="1797558600")
        return subprocess.run(["bash",str(self.script),"chain"],env=env,cwd=self.p,
                              text=True,capture_output=True,timeout=10)

    def test_handoff(self):
        result=self.run_queue()
        self.assertEqual(result.returncode,0,result.stderr)
        events=[line.split()[-1] for line in (self.k/"bd.status").read_text().splitlines()]
        self.assertEqual(events,["waiting_for_A","B","B_pass","D","D_pass","exit=0"])

    def test_failed_check_does_not_launch_act(self):
        self.write(self.b/"scripts/verify_milk_run.py","raise SystemExit(1)")
        self.assertNotEqual(self.run_queue().returncode,0)
        self.assertFalse((self.p/"checkpoints/D_20261215").exists())
