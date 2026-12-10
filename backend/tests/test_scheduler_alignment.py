import sys
import unittest
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT_DIR))

from apscheduler.triggers.interval import IntervalTrigger
from tzlocal import get_localzone

from backend.app.engine.scheduler_service import aligned_interval_anchor


class TestIntervalAlignment(unittest.TestCase):
    """Jobs de intervalo devem disparar em horários cheios, não a partir do cadastro/início do serviço."""

    def _next_fires(self, seconds: int, now: datetime, count: int = 3):
        tz = get_localzone()
        now = now.replace(tzinfo=tz)
        trigger = IntervalTrigger(seconds=seconds, start_date=aligned_interval_anchor(now.replace(tzinfo=None)), timezone=tz)
        fires, prev = [], None
        current = now
        for _ in range(count):
            nxt = trigger.get_next_fire_time(prev, current)
            fires.append(nxt.strftime("%H:%M"))
            prev, current = nxt, nxt
        return fires

    def test_alignment(self):
        now = datetime(2026, 12, 10, 14, 7, 23)  # serviço iniciado/job salvo às 14:07:23
        self.assertEqual(self._next_fires(30 * 60, now), ["14:30", "15:00", "15:30"])
        self.assertEqual(self._next_fires(3600, now), ["15:00", "16:00", "17:00"])
        self.assertEqual(self._next_fires(2 * 3600, now), ["16:00", "18:00", "20:00"])
        self.assertEqual(self._next_fires(10 * 60, now), ["14:10", "14:20", "14:30"])
        self.assertEqual(self._next_fires(15 * 60, now), ["14:15", "14:30", "14:45"])

    def test_crosses_midnight(self):
        now = datetime(2026, 12, 10, 23, 41, 0)
        self.assertEqual(self._next_fires(30 * 60, now), ["00:00", "00:30", "01:00"])


if __name__ == "__main__":
    unittest.main()
