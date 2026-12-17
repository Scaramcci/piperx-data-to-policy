import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.pi05_interval import run_slot


class RunInterval(unittest.TestCase):
    def test_first_concurrent_and_remaining_wait(self):
        with tempfile.TemporaryDirectory() as root, patch("scripts.pi05_interval.time") as clock:
            out = Path(root)
            clock.monotonic.return_value = 100
            with run_slot(out):
                with self.assertRaises(SystemExit), run_slot(out):
                    self.fail("second launch")
            clock.sleep.assert_not_called()
            clock.monotonic.return_value = 103
            with run_slot(out):
                clock.sleep.assert_called_once_with(7)
                clock.monotonic.return_value = 150
            clock.monotonic.return_value = 161
            with run_slot(out):
                self.assertEqual(clock.sleep.call_count, 1)

    def test_interrupt_and_abrupt_exit(self):
        with tempfile.TemporaryDirectory() as root, patch("scripts.pi05_interval.time") as clock:
            out = Path(root)
            clock.monotonic.return_value = 150
            with self.assertRaises(KeyboardInterrupt), run_slot(out):
                raise KeyboardInterrupt
            with run_slot(out):
                clock.sleep.assert_called_once_with(10)
            (out/".pi05_last_exit").write_text("active")
            with run_slot(out):
                self.assertEqual(clock.sleep.call_count, 2)
                clock.sleep.assert_called_with(10)
