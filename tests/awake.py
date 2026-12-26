"""Isolated test of USB recovery. Never writes to the controller."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import awake


class Recovery(unittest.TestCase):
    @patch.object(awake,'reset')
    @patch.object(awake,'read',return_value='suspended')
    def test_suspend(self,read,reset):
        guard=awake.Guard()
        for _ in range(10):
            guard.tick()
        reset.assert_not_called()
        guard.confirmed=True
        for _ in range(3):
            guard.tick()
        reset.assert_not_called()
        guard.tick()
        reset.assert_called_once()
        guard.retry_after=0
        for _ in range(12):
            guard.tick()
        reset.assert_called_once()

    @patch.object(awake,'reset')
    @patch.object(awake,'read',side_effect=['suspended','suspended','not attached','suspended','suspended'])
    def test_short_suspend(self,read,reset):
        guard=awake.Guard()
        guard.confirmed=True
        for _ in range(5):
            guard.tick()
        reset.assert_not_called()


if __name__=='__main__':
    unittest.main()
