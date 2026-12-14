from collections import Counter
from contextlib import redirect_stderr
import io
from itertools import permutations
import unittest

from scripts.record_manual import COLORS, LAYOUTS, layout_plan, parse_args


class LayoutPlanTest(unittest.TestCase):
    def test_every_slot(self):
        for rounds in (5, 10, 15):
            plan = layout_plan(rounds)
            self.assertEqual(len(plan), 18 * rounds)
            self.assertEqual({s["left_to_right"] for s in plan},
                             {"".join(p) for p in permutations("红蓝黄")})
            self.assertEqual(plan[0]["left_to_right"], "红蓝黄")
            self.assertEqual(plan[3 * rounds]["left_to_right"], "红黄蓝")
            ids = {layout: f"L{i:02}" for i, (layout, _) in enumerate(LAYOUTS, 1)}
            ids["红蓝黄"] = "L06"
            for i, row in enumerate(plan):
                block, within = divmod(i, 3 * rounds)
                cycle, position = divmod(within, 3)
                layout = plan[block * 3 * rounds]["left_to_right"]
                self.assertEqual(row["slot"], i + 1)
                self.assertEqual(row["block"], block + 1)
                self.assertEqual(row["round_in_layout"], cycle + 1)
                self.assertEqual(row["left_to_right"], layout)
                self.assertEqual(row["planned_layout"], ids[layout])
                self.assertEqual(row["target_position"], "左中右"[position])
                self.assertEqual(COLORS[row["color"]], layout[position])
                self.assertIn("the " + row["color"] + " milk carton", row["task"])
            self.assertEqual(Counter((s["color"], s["target_position"]) for s in plan),
                             {(c, p): 2 * rounds for c in COLORS for p in "左中右"})

    def test_options(self):
        self.assertEqual(parse_args(["--color", "all"]).rounds, 10)
        self.assertEqual(parse_args(["--color", "red"]).per_color, 20)
        self.assertIsNone(parse_args(["--color", "all", "--per-color", "20"]).rounds)
        for n in (5, 10, 15):
            args = ["--color", "all", "--rounds", str(n), "--start-at"]
            self.assertEqual(parse_args(args + [str(n * 18)]).per_color, n * 6)
            for invalid in (0, 18 * n + 1):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    parse_args(args + [str(invalid)])
        for args in (["--color", "red", "--rounds", "10"], ["--color", "all", "--preview", "--live"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parse_args(args)
