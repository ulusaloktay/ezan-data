"""Where an authority's summer rule differs from Aladhan's, a fixed minute tune is not
enough: imsak and isha are also limited to a share of the night.

    imsak = later of   (Aladhan fajr + minutes,  sunrise - share_fajr * night)
    isha  = earlier of (Aladhan isha + minutes,  maghrib + share_isha * night)

night = sunrise + 24 h - maghrib of the same day, after the minutes. The app does
the same (PrayerTuneService), and then adds its safety margin (MARGIN).
Minutes since midnight everywhere. Maghrib also has minutes per month, because the
difference changes with the season and iftar should not be late all year for the
sake of one season.
"""

from datetime import timedelta

PRAYERS = ("fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha")
# What the app adds to calculated times afterwards (PrayerSafetyMargin).
MARGIN = {"fajr": -1, "sunrise": -1, "dhuhr": 1, "asr": 1, "maghrib": 1, "isha": 1}
# Showing these later than official is the worse error; for the others, earlier is.
LATE_IS_WORSE = ("fajr", "sunrise")
WORSE_WEIGHT = 3
MINUTES = range(-12, 13)
# Two things must never happen, whatever the average says (the fast depends on
# them): maghrib before official, and, on nights at least this long (all of
# Ramadan for years to come), imsak after official.
LONG_NIGHT = 11 * 60
# One more minute for iftar: places that were not measured can sit a minute off
# (found in Dornbirn, 2026-12).
MAGHRIB_GUARD = 1
# A month's value also covers this many days either side of it.
NEIGHBOUR_DAYS = 5
SHARES = [x / 1000 for x in range(150, 241)]


def _night_share(share, night):
    return int(share * night + 0.5)


def apply(day, minutes, rule):
    out = {p: (day[p] + minutes[p]) % 1440 for p in PRAYERS}
    night = (out["sunrise"] - out["maghrib"]) % 1440
    limit = _night_share(rule["fajr"], night)
    if (out["sunrise"] - out["fajr"]) % 1440 > limit:
        out["fajr"] = (out["sunrise"] - limit) % 1440
    limit = _night_share(rule["isha"], night)
    if (out["isha"] - out["maghrib"]) % 1440 > limit:
        out["isha"] = (out["maghrib"] + limit) % 1440
    return out


def error(shown, official):
    """Signed minutes shown - official, across midnight."""
    return (shown - official + 720) % 1440 - 720


def cost(prayer, errors):
    worse = 1 if prayer in LATE_IS_WORSE else -1
    return sum(abs(e) * (WORSE_WEIGHT if e * worse > 0 else 1) for e in errors)


def maghrib_by_month(samples):
    """samples: [(date, app day, official day)]. Twelve never-early minute values."""
    needed = {}
    for day, app, official in samples:
        value = -error(app["maghrib"] + MARGIN["maghrib"], official["maghrib"])
        for shift in (-NEIGHBOUR_DAYS, 0, NEIGHBOUR_DAYS):
            month = (day + timedelta(days=shift)).month
            needed[month] = max(value, needed.get(month, value))
    if len(needed) != 12:
        raise ValueError("maghrib needs every month")
    return [needed[month] + MAGHRIB_GUARD for month in range(1, 13)]


def fit(samples):
    """samples: [(app day, official day)]. Returns (minutes, rule)."""
    minutes = dict.fromkeys(PRAYERS, 0)
    for prayer in ("sunrise", "dhuhr", "asr"):
        minutes[prayer] = min(MINUTES, key=lambda m: (cost(prayer, [
            error(day[prayer] + m + MARGIN[prayer], official[prayer])
            for day, official in samples]), abs(m)))

    needed = max(-error(day["maghrib"] + MARGIN["maghrib"], official["maghrib"])
                 for day, official in samples)
    minutes["maghrib"] = needed + MAGHRIB_GUARD

    # imsak and isha: minutes and share together. The night only depends on
    # sunrise and maghrib, which are settled above.
    nights = [((day["sunrise"] + minutes["sunrise"]) % 1440,
               (day["maghrib"] + minutes["maghrib"]) % 1440) for day, _ in samples]
    rule = {}
    for prayer, anchor, sign in (("fajr", 0, -1), ("isha", 1, 1)):
        offsets = []
        for (day, official), (sunrise, maghrib) in zip(samples, nights):
            base = (sunrise, maghrib)[anchor]
            night = (sunrise - maghrib) % 1440
            # distance from the anchor, positive away from the day
            offsets.append((sign * error(day[prayer], base), night,
                            sign * error(official[prayer], base)))

        def total(choice):
            m, share = choice
            return cost(prayer, [
                sign * min(own + sign * m, _night_share(share, night))
                + MARGIN[prayer] - sign * theirs
                for own, night, theirs in offsets])

        def never_late_on_long_nights(choice):
            m, share = choice
            return prayer != "fajr" or all(
                sign * min(own + sign * m, _night_share(share, night))
                + MARGIN[prayer] - sign * theirs <= 0
                for own, night, theirs in offsets if night >= LONG_NIGHT)

        minutes[prayer], rule[prayer] = min(
            (c for c in ((m, share) for m in MINUTES for share in SHARES)
             if never_late_on_long_nights(c)),
            key=lambda c: (total(c), abs(c[0]), c[1]))
    return minutes, rule
