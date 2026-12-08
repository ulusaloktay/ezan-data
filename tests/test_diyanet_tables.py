import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from diyanet_tables import check, fold, options, parse_days  # noqa: E402


def row(day, hijri, times):
    cells = "".join(f"<td>{t}</td>\n  " for t in times)
    return f"<tr>\n <td>{day}</td>\n <td>{hijri}</td>\n {cells}</tr>"


TIMES = ["05:39", "07:06", "12:08", "14:39", "17:00", "18:21"]


class DiyanetTablesTest(unittest.TestCase):
    def test_parses_times_and_hijri(self):
        days = parse_days(row("05 Aralık 2026 Cumartesi", "26 Cemaziyelahir 1448", TIMES))
        self.assertEqual(days, {"2026-12-05": [*TIMES, 26, 6, 1448]})

    def test_unknown_hijri_month_is_an_error(self):
        with self.assertRaises(ValueError):
            parse_days(row("05 Aralık 2026 Cumartesi", "26 Xyz 1448", TIMES))

    def test_stale_or_jumping_table_is_rejected(self):
        days = {"2026-12-05": [*TIMES, 26, 6, 1448], "2026-12-06": [*TIMES, 27, 6, 1448]}
        check(days, date(2026, 12, 5))
        with self.assertRaises(ValueError):
            check(days, date(2026, 12, 6))
        days["2026-12-06"] = ["05:39", "07:06", "12:08", "15:18", "17:00", "18:21", 27, 6, 1448]
        with self.assertRaises(ValueError):
            check(days, date(2026, 12, 5))

    def test_fold_and_options(self):
        self.assertEqual(fold("ŞIRVAN"), "sirvan")
        self.assertEqual(fold("Şanlıurfa"), "sanliurfa")
        page = '<select class="x" name="state"><option value="568">SİİRT</option></select>'
        self.assertEqual(options(page, "state"), [("568", "SİİRT")])


if __name__ == "__main__":
    unittest.main()
