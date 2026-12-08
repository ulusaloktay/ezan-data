import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import official_tables as tables  # noqa: E402


def tj_row(day, *ranges):
    cells = "".join(f"<td>{c}</td>" for c in ("Сешанбе", day, "20.06.1448", *ranges))
    return f'<tr class="passed">\n {cells}\n</tr>'


# Dushanbe, 1 and 2 December 2026, as published on shuroiulamo.tj.
TJ_PAGE = "<table>" + tj_row(
    "01.12.2026", "05:51 - 07:21", "12:40 - 15:20", "15:21 - 16:54",
    "16:55 - 17:15", "17:16 - 17:56", "18:46 - 05:50",
) + tj_row(
    "02.12.2026", "05:52 - 07:22", "12:40 - 15:19", "15:20 - 16:53",
    "16:54 - 17:14", "17:15 - 17:55", "18:45 - 05:51",
) + "</table>"


class Tajikistan(unittest.TestCase):
    def test_takes_the_start_of_each_prayer_and_skips_the_disliked_time(self):
        self.assertEqual(
            tables.parse_tajikistan(TJ_PAGE)["2026-12-01"],
            ["05:51", "07:21", "12:40", "15:21", "17:16", "18:46"],
        )

    def test_page_without_rows_is_rejected(self):
        with self.assertRaises(ValueError):
            tables.check(tables.parse_tajikistan("<table></table>"), date(2026, 12, 1))


def day(*times):
    return list(times)


class Check(unittest.TestCase):
    def test_daylight_saving_change_is_not_a_bad_page(self):
        tables.check({
            "2027-03-27": day("04:00", "05:30", "12:00", "15:00", "18:30", "20:00"),
            "2027-03-28": day("04:57", "06:27", "13:00", "16:02", "19:34", "21:04"),
        }, date(2027, 3, 27))

    def test_a_wild_jump_is_a_bad_page(self):
        with self.assertRaises(ValueError):
            tables.check({
                "2027-02-01": day("04:00", "05:30", "12:00", "15:00", "18:30", "20:00"),
                "2027-02-02": day("04:00", "05:30", "12:00", "15:00", "19:00", "20:00"),
            }, date(2027, 2, 1))

    def test_stale_table_is_rejected(self):
        with self.assertRaises(ValueError):
            tables.check(tables.parse_tajikistan(TJ_PAGE), date(2027, 1, 5))


class Publish(unittest.TestCase):
    def test_keeps_earlier_days_and_lists_the_place(self):
        place = {"id": "tj-dushanbe", "source": "tajikistan", "country": "TJ",
                 "name": "Dushanbe", "lat": 38.56, "lng": 68.79}
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            old = {"2026-11-30": day("05:50", "07:20", "12:40", "15:21", "17:16", "18:46")}
            (out / "tj-dushanbe.json").write_text(json.dumps({"id": "tj-dushanbe", "days": old}))

            tables.publish(out, place, tables.parse_tajikistan(TJ_PAGE), date(2026, 12, 1))
            tables.write_places(out, [place, {**place, "id": "never-fetched"}])

            days = json.loads((out / "tj-dushanbe.json").read_text())["days"]
            self.assertEqual(list(days), ["2026-11-30", "2026-12-01", "2026-12-02"])
            listed = json.loads((out / "places.json").read_text())["places"]
            self.assertEqual(
                listed,
                [{"id": "tj-dushanbe", "country": "TJ", "lat": 38.56, "lng": 68.79,
                  "km": tables.RADIUS_KM}],
            )


if __name__ == "__main__":
    unittest.main()
