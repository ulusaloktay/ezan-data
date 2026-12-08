import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from prayer_check import tune_for  # noqa: E402
from prayer_sources import parse_acju, parse_muftyat  # noqa: E402

ACJU = """
       DATE      FAJR       SUNRISE    LUHR       ASR-SHAFIE  ASR-HANAFI  MAGRIB     ISHA
      1-Dec    4:45 AM     6:07 AM    12:01 PM    3:23 PM     4:15 PM    5:54 PM    7:07 PM
     2-Dec     4:46 AM     6:08 AM    11:59 AM    3:23 PM     4:16 PM    5:54 PM    7:07 PM
"""


class MoreSourcesTest(unittest.TestCase):
    def test_muftyat_reads_the_prayer_columns(self):
        table = parse_muftyat({"result": [{
            "imsak": "06:09", "fajr": "05:59", "sunrise": "07:21", "dhuhr": "11:59",
            "asr": "14:48", "sunset": "16:27", "maghrib": "16:30", "isha": "17:53",
            "Date": "2026-01-01"}]})
        self.assertEqual(table, {date(2026, 1, 1): {
            "fajr": 359, "sunrise": 441, "dhuhr": 719, "asr": 888, "maghrib": 990, "isha": 1073}})

    def test_acju_uses_the_asr_column_of_the_school(self):
        hanafi = parse_acju(ACJU, 2026, school=1)
        self.assertEqual(hanafi[date(2026, 12, 1)], {
            "fajr": 285, "sunrise": 367, "dhuhr": 721, "asr": 975, "maghrib": 1074, "isha": 1147})
        self.assertEqual(parse_acju(ACJU, 2026, school=0)[date(2026, 12, 2)]["asr"], 923)
        self.assertEqual(hanafi[date(2026, 12, 2)]["dhuhr"], 719)

    def test_acju_skips_a_leap_day_row_in_a_common_year(self):
        row = "  29-Feb  5:00 AM  6:00 AM 12:00 PM 3:00 PM 4:00 PM 6:00 PM 7:00 PM"
        self.assertEqual(parse_acju(row, 2026, school=1), {})

    def test_fajr_never_late_follows_the_latest_day(self):
        self.assertEqual(tune_for("fajr", [-13, -5]), 9)
        self.assertEqual(tune_for("fajr", [-13, -5], fajr_never_late=True), 5)


if __name__ == "__main__":
    unittest.main()
