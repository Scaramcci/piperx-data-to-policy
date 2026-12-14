import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from scripts.record_manual import (COLLECTION, parse_args, retake_hint, retake_plan,
                                   retake_remaining, single_plan)


class RetakeTest(unittest.TestCase):
    def test_plan(self):
        version, plan = retake_plan()
        self.assertEqual(len(plan), 37)
        self.assertEqual(len({s["retake_id"] for s in plan}), 37)
        self.assertEqual(Counter(s['color'] for s in plan), {'blue':21,'yellow':14,'red':2})
        self.assertEqual([s["slot"] for s in plan if s['optional']], [36,37])
        self.assertEqual([s["slot"] for p,s in zip(plan, plan[1:]) if p['left_to_right']!=s['left_to_right']],
                         [2,12,32,33,34])
        for i,s in enumerate(plan):
            original = single_plan(s['color'],10)[s['original_slot']-1]
            for key in ('task','left_to_right','planned_layout','target_position'):
                self.assertEqual(s[key],original[key])
            if i in (21,35):
                self.assertIn('换目标颜色',retake_hint(s,plan[i-1]))
        self.assertEqual(parse_args(['--color','retake','--preview']).save_path,COLLECTION/'补录')
        self.assertNotEqual(parse_args(['--color','retake']).save_path,COLLECTION/'补录')

    def test_resume(self):
        version,plan = retake_plan()
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            def write(name,rows,**values):
                data=dict(plan_version=version,synthetic=False,finished_at='now',episodes=rows)
                data.update(values)
                p=folder/name/'meta/piper_capture.json'
                p.parent.mkdir(parents=True)
                p.write_text(json.dumps(data))
            rows=[dict(s,frames=310,outcome='pending_review') for s in plan]
            write('saved',rows[:21])
            write('failed',[dict(rows[21],outcome='failure'),dict(rows[22],quality_status='excluded')])
            write('other',rows,plan_version='other')
            write('sim',rows,synthetic=True)
            write('repeat',rows[:3])
            write('wrong',[dict(rows[21],color='blue')])
            self.assertEqual(retake_remaining(plan,folder,version),plan[21:])
            write('second',rows[21:35])
            self.assertEqual(retake_remaining(plan,folder,version),plan[35:])
            write('last',rows[35:])
            self.assertEqual(retake_remaining(plan,folder,version),[])
