import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import night_rule  # noqa: E402


def clock(text):
    return int(text[:2]) * 60 + int(text[3:])


# Berlin-like June day as the app computes it: night from 21:30 to 04:45.
JUNE = {"fajr": clock("02:34"), "sunrise": clock("04:45"), "dhuhr": clock("13:00"),
        "asr": clock("17:20"), "maghrib": clock("21:30"), "isha": clock("23:41")}
DECEMBER = {"fajr": clock("06:09"), "sunrise": clock("08:07"), "dhuhr": clock("12:00"),
            "asr": clock("13:36"), "maghrib": clock("15:53"), "isha": clock("17:50")}
NO_MINUTES = dict.fromkeys(night_rule.PRAYERS, 0)


class Apply(unittest.TestCase):
    def test_summer_night_is_limited_to_a_share_of_the_night(self):
        out = night_rule.apply(JUNE, NO_MINUTES, {"fajr": 0.2, "isha": 0.2})
        night = JUNE["sunrise"] + 1440 - JUNE["maghrib"]  # 435 minutes
        self.assertEqual(out["isha"], JUNE["maghrib"] + 87)
        self.assertEqual(out["fajr"], JUNE["sunrise"] - 87)
        self.assertEqual(night, 435)

    def test_long_winter_night_is_left_alone_apart_from_minutes(self):
        out = night_rule.apply(DECEMBER, {**NO_MINUTES, "isha": -7}, {"fajr": 0.2, "isha": 0.2})
        self.assertEqual(out["isha"], DECEMBER["isha"] - 7)
        self.assertEqual(out["fajr"], DECEMBER["fajr"])


def official_for(day):
    return {p: day[p] + night_rule.MARGIN[p] for p in night_rule.PRAYERS}


class Fit(unittest.TestCase):
    def test_recovers_the_rule_that_produced_the_official_times(self):
        rule = {"fajr": 0.21, "isha": 0.185}
        minutes = {**NO_MINUTES, "asr": 1, "isha": -7}
        samples = []
        for day in (JUNE, DECEMBER):
            shown = night_rule.apply(day, minutes, rule)
            official = {p: shown[p] + night_rule.MARGIN[p] for p in night_rule.PRAYERS}
            samples.append((day, official))

        found_minutes, found_rule = night_rule.fit(samples)

        for day, official in samples:
            shown = night_rule.apply(day, found_minutes, found_rule)
            for prayer in night_rule.PRAYERS:
                extra = night_rule.MAGHRIB_GUARD if prayer == "maghrib" else 0
                self.assertEqual(shown[prayer] + night_rule.MARGIN[prayer],
                                 official[prayer] + extra, prayer)

    def test_maghrib_is_never_earlier_than_official_even_for_one_day(self):
        # Nine days agree with the app, one needs two minutes more.
        samples = [(DECEMBER, official_for(DECEMBER)) for _ in range(9)]
        late_day = official_for(DECEMBER)
        late_day["maghrib"] += 2
        samples.append((DECEMBER, late_day))

        minutes, rule = night_rule.fit(samples)

        for day, official in samples:
            shown = night_rule.apply(day, minutes, rule)
            self.assertGreaterEqual(shown["maghrib"] + night_rule.MARGIN["maghrib"], official["maghrib"])

    def test_imsak_is_never_late_on_long_nights(self):
        # Long nights (Ramadan falls in them for years to come): one day is earlier.
        samples = [(DECEMBER, official_for(DECEMBER)) for _ in range(9)]
        early_day = official_for(DECEMBER)
        early_day["fajr"] -= 2
        samples.append((DECEMBER, early_day))

        minutes, rule = night_rule.fit(samples)

        for day, official in samples:
            shown = night_rule.apply(day, minutes, rule)
            self.assertLessEqual(shown["fajr"] + night_rule.MARGIN["fajr"], official["fajr"])


class MaghribByMonth(unittest.TestCase):
    def test_each_month_gets_its_own_never_early_minutes_with_a_margin_in_days(self):
        def sample(day, extra):
            official = official_for(DECEMBER)
            official["maghrib"] += extra
            return day, DECEMBER, official

        samples = [sample(date(2026, month, 15), -1) for month in range(1, 13)]
        samples.append(sample(date(2026, 9, 10), 2))   # September needs two more
        samples.append(sample(date(2026, 3, 29), 1))   # close to April: April too

        by_month = night_rule.maghrib_by_month(samples)

        self.assertEqual(len(by_month), 12)
        guard = night_rule.MAGHRIB_GUARD
        self.assertEqual(guard, 1)
        self.assertEqual(by_month[8], 2 + guard)
        self.assertEqual([by_month[2], by_month[3]], [1 + guard, 1 + guard])
        self.assertEqual(by_month[1], -1 + guard)


if __name__ == "__main__":
    unittest.main()
