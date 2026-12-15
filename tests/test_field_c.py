import csv
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts.field_c import cards, new_session, summary


class FieldCard(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"card"

    def test_coverage_and_prefix(self):
        full=list(cards(18))
        for n in (3,9,18):
            rows=list(cards(n))
            self.assertEqual(rows,full[:n])
            self.assertEqual(Counter(row[2] for row in rows),{c:n//3 for c in "红黄蓝"})
            for i,layout,target,prompt in rows:
                self.assertEqual(set(layout),set("红黄蓝"))
                self.assertIn(dict(红="red",黄="yellow",蓝="blue")[target],prompt)
            if n>=9:
                counts=Counter((row[2],row[1].index(row[2])) for row in rows)
                self.assertEqual(len(counts),9)
                self.assertEqual(set(counts.values()),{n//9})

    def test_zero_is_not_failure(self):
        new_session(self.path,0,0)
        self.assertIn("未测",summary(self.path))
        self.assertNotIn("0/0",summary(self.path))
        with self.assertRaises(FileExistsError):
            new_session(self.path,0,0)

    def test_cap(self):
        with self.assertRaises(ValueError):
            new_session(self.path,9,112)
        new_session(self.path,9,111)

    def fill(self,results):
        file=self.path/"score.csv"
        with file.open(encoding="utf-8-sig") as f:
            rows=list(csv.reader(f))
        for row,(outcome,evidence) in zip(rows[1:],results):
            row[4:6]=[outcome,evidence]
        with file.open("w",encoding="utf-8-sig",newline="") as f:
            csv.writer(f).writerows(rows)

    def test_early_stop(self):
        new_session(self.path,9,5)
        self.fill([("成功","case01"),("接管","case02"),("未判定","case03")])
        report=summary(self.path)
        self.assertIn("共用 8/120",report)
        self.assertIn("未执行 6",report)
        self.assertIn("确认自主成功 1/3",report)
        self.assertIn("接管 1 次，未判定 1 次",report)

    def test_no_skips_or_unsubstantiated_success(self):
        new_session(self.path,3,0)
        for results in [[("",""),("成功","case02")],[("成功","")],[("","case01")]]:
            self.fill(results)
            with self.assertRaises(ValueError):
                summary(self.path)
