import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from prayer_sources import parse_habous  # noqa: E402

SCRIPT = ('(window.HORAIRES_MOIS=window.HORAIRES_MOIS||[]).push({"annee":2026,"mois":12,'
          '"cols":["Fajr","Chorouq","Dhuhr","Asr","Maghrib","Ishae"],"villes":['
          '{"c":1,"n":"الرباط","h":[["05:41","07:11","12:21","15:00","17:22","18:42"],'
          '["05:41","07:12","12:22","15:00","17:22","18:42"]]},'
          '{"c":2,"n":"x","h":[["06:00","07:00","12:00","15:00","17:00","18:00"]]}]});')


class HabousTest(unittest.TestCase):
    def test_reads_one_city_by_code(self):
        table = parse_habous(SCRIPT, 1)
        self.assertEqual(sorted(table), [date(2026, 12, 1), date(2026, 12, 2)])
        self.assertEqual(table[date(2026, 12, 2)], {
            "fajr": 341, "sunrise": 432, "dhuhr": 742, "asr": 900, "maghrib": 1042, "isha": 1122})

    def test_unknown_city_is_an_error(self):
        with self.assertRaises(RuntimeError):
            parse_habous(SCRIPT, 99)


if __name__ == "__main__":
    unittest.main()
