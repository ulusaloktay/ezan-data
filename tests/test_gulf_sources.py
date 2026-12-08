import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import prayer_check  # noqa: E402
from prayer_sources import PRAYERS, parse_mara, parse_szgmc  # noqa: E402

# pdftotext prints the Arabic page right to left: isha maghrib asr dhuhr sunrise fajr date,
# two half pages on a line, with direction marks around every number.
SZGMC = (
    "  ‫‪5:53‬‬  19:58  ‪8:42‬  7:17  3:50  12:30   5:38  4:13  "
    "‪2025/07/11‬  16  20:34  06:09  8:44  7:18  3:46  12:28   5:32  4:06  2025/06/26\n"
    # a row whose columns came out shifted must be dropped, not read as times
    "  11:32  12:47  6:27  9:35  12:00  1:15  2025/11/07\n"
)

MARA = """<table><tr><th>المنطقة</th></tr>
<tr><td>مسقط</td><td>05:27</td><td>06:43</td><td>12:26</td><td>03:40</td><td>06:04</td><td>07:16</td></tr>
<tr><td>نزوى</td><td>05:28</td><td>06:44</td><td>12:28</td><td>03:42</td><td>06:07</td><td>07:18</td></tr>
</table>"""


class GulfSourcesTest(unittest.TestCase):
    def test_szgmc_reads_both_half_pages_and_drops_shifted_rows(self):
        table = parse_szgmc(SZGMC)
        self.assertEqual(sorted(table), [date(2025, 6, 26), date(2025, 7, 11)])
        self.assertEqual(table[date(2025, 7, 11)], {
            "fajr": 253, "sunrise": 338, "dhuhr": 750, "asr": 950, "maghrib": 1157, "isha": 1242})

    def test_mara_reads_one_region_on_a_24_hour_clock(self):
        self.assertEqual(parse_mara(MARA, "مسقط"), {
            "fajr": 327, "sunrise": 403, "dhuhr": 746, "asr": 940, "maghrib": 1084, "isha": 1156})
        self.assertIsNone(parse_mara(MARA, "صحار"))

    def test_a_prayer_kept_as_calculated_gets_no_tune_and_no_spread_problem(self):
        days = [date(2027, 1, 1) + timedelta(days=i) for i in range(40)]
        calculated = {d: dict(zip(PRAYERS, (300, 400, 720, 900, 1080, 1170))) for d in days}
        # official maghrib is 3 minutes after the calculation; isha swings by 14 minutes
        official = {d: {**calculated[d], "maghrib": 1083, "isha": 1155 + i % 15}
                    for i, d in enumerate(days)}
        country = {"official": "x", "source": "fake", "method": 8, "school": 0,
                   "latitude_adjustment": 3, "keep_calculated": ["isha"],
                   "places": [{"name": "P", "id": "p", "lat": 0, "lng": 0}]}
        problems = []
        with mock.patch.dict(prayer_check.FETCHERS, {"fake": lambda place: official}), \
                mock.patch.object(prayer_check, "aladhan", lambda *a: calculated), \
                mock.patch.object(prayer_check.time, "sleep", lambda s: None):
            entry, _ = prayer_check.fixed_tune("XX", country, problems)
        self.assertEqual(problems, [])
        self.assertEqual(entry["minutes"]["isha"], 0)
        self.assertEqual(entry["regions"][0]["minutes"]["isha"], 0)
        self.assertEqual(entry["minutes"]["maghrib"], 3)


if __name__ == "__main__":
    unittest.main()
