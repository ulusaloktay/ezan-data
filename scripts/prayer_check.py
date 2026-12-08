"""Compare the app's prayer times with official tables and derive per-country tunes.

For every country in registry/prayer_sources.json and every reference place,
diff = app time - official time (minutes) for each day both sources cover.
The tune is the number of minutes the app adds to each prayer:

- fajr (the app shows one time for both the end of suhoor and the start of
  fajr): minimise the largest error either way. A country with
  "fajr_never_late" is treated like sunrise instead.
- sunrise (end of fajr time): never later than official  -> tune = -max(diff)
- dhuhr, asr, maghrib, isha: never earlier than official -> tune = -min(diff)
  (praying or breaking the fast before the official time is the worse error)

Prayers listed in a country's "keep_calculated" are left untuned: their official
rule differs by season in a way minutes cannot express.

Each reference place gets its own tune ("regions": the app uses the nearest
one within radius_km). The country-wide tune, used farther away, takes the
worst case over all places, so it is on the safe side everywhere we measured.
Writes prayer_tune.json and reports/prayer/<CC>.json.

A country with "night_rule" in the registry also gets summer limits for imsak and
isha (night_rule.py). It goes under "adapted", which older app versions ignore.

    python3 scripts/prayer_check.py [--country TR]
"""

import argparse
import statistics
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load_json, save_json  # noqa: E402
from prayer_sources import FETCHERS, PRAYERS, aladhan  # noqa: E402
import night_rule  # noqa: E402

REGISTRY = ROOT / "registry" / "prayer_sources.json"
TUNE = ROOT / "prayer_tune.json"
REPORTS = ROOT / "reports" / "prayer"
MAX_TUNE = 15
# A day whose difference is this far from the median is more likely a typo in
# a table than a real difference; it stops the run so a human looks at it.
OUTLIER = 5
# If a constant tune still leaves this much spread at a single place, that
# place needs its official table in the app rather than a tune.
MAX_RESIDUAL_SPREAD = 4
REGION_RADIUS_KM = 100
# A summer rule needs the whole year; and if it still misses by this much on
# some day, the rule no longer describes the authority: a human has to look.
MIN_NIGHT_DAYS = 300
MAX_NIGHT_ERROR = 20


def round_half_up(value):
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def tune_for(prayer, diffs, fajr_never_late=False):
    low, high = min(diffs), max(diffs)
    if prayer == "fajr" and not fajr_never_late:
        return -round_half_up((low + high) / 2)
    if prayer in ("fajr", "sunrise"):
        return -high
    return -low


def tune_and_residual(diffs, where, problems, fajr_never_late=False, keep=()):
    minutes = {p: 0 if p in keep else tune_for(p, diffs[p], fajr_never_late) for p in PRAYERS}
    residual = {p: [min(diffs[p]) + minutes[p], max(diffs[p]) + minutes[p]] for p in PRAYERS}
    for prayer, value in minutes.items():
        if abs(value) > MAX_TUNE:
            problems.append(f"{where} {prayer}: tune {value:+d} exceeds ±{MAX_TUNE}")
    return minutes, residual


def measure(country):
    fetch = FETCHERS[country["source"]]
    diffs = {p: [] for p in PRAYERS}
    places = []
    for place in country["places"]:
        official = fetch(place)
        app = {}
        for year, month in sorted({(d.year, d.month) for d in official}):
            app.update(aladhan(place, country, year, month))
            time.sleep(0.3)
        days = sorted(set(official) & set(app))
        if len(days) < 28:
            raise SystemExit(f"{place['name']}: only {len(days)} comparable days")
        per_place, place_diffs = {}, {}
        for prayer in PRAYERS:
            values = [app[d][prayer] - official[d][prayer] for d in days]
            median = statistics.median(values)
            outliers = [(d.isoformat(), v) for d, v in zip(days, values) if abs(v - median) > OUTLIER]
            # With fajr_never_late the tune follows the latest day, so days where the app
            # is far earlier (high-latitude summers) cannot make anything late.
            if outliers and prayer not in country.get("keep_calculated", ()) \
                    and not (prayer == "fajr" and country.get("fajr_never_late")):
                raise SystemExit(f"{place['name']} {prayer}: suspicious days {outliers[:5]}; check the official table")
            diffs[prayer].extend(values)
            place_diffs[prayer] = values
            per_place[prayer] = {"min": min(values), "max": max(values), "median": median}
        places.append({"place": place, "diffs": place_diffs, "report": {
            "name": place["name"], "id": place["id"], "from": days[0].isoformat(),
            "to": days[-1].isoformat(), "days": len(days), "app_minus_official": per_place}})
    return diffs, places


def adapt(code, country, problems):
    """Entry and report for a country that needs a summer rule."""
    fetch = FETCHERS[country["source"]]
    per_place = []
    for place in country["places"]:
        official = fetch(place)
        app = {}
        for year, month in sorted({(d.year, d.month) for d in official}):
            app.update(aladhan(place, country, year, month))
            time.sleep(0.3)
        days = sorted(set(official) & set(app))
        if len(days) < MIN_NIGHT_DAYS:
            raise SystemExit(f"{place['name']}: only {len(days)} comparable days")
        per_place.append((place, days, [(app[d], official[d]) for d in days]))

    minutes, rule = night_rule.fit([pair for _, _, pairs in per_place for pair in pairs])
    by_month = night_rule.maghrib_by_month(
        [(d, *pair) for _, days, pairs in per_place for d, pair in zip(days, pairs)])

    places = []
    for place, days, pairs in per_place:
        errors = {p: [] for p in PRAYERS}
        for day, (app_day, official_day) in zip(days, pairs):
            shown = night_rule.apply(app_day, {**minutes, "maghrib": by_month[day.month - 1]}, rule)
            for prayer in PRAYERS:
                errors[prayer].append(night_rule.error(
                    shown[prayer] + night_rule.MARGIN[prayer], official_day[prayer]))
        summary = {p: {"min": min(v), "max": max(v),
                       "mean_abs": round(sum(map(abs, v)) / len(v), 1)} for p, v in errors.items()}
        for prayer, values in summary.items():
            if max(-values["min"], values["max"]) > MAX_NIGHT_ERROR:
                problems.append(f"{code}/{place['name']} {prayer}: still {values['min']:+d}.."
                                f"{values['max']:+d} min with the summer rule")
        places.append({"name": place["name"], "id": place["id"], "from": days[0].isoformat(),
                       "to": days[-1].isoformat(), "days": len(days), "app_minus_official": summary})

    entry = {"official": country["official"], "method": country["method"],
             "school": country["school"], "latitude_adjustment": country["latitude_adjustment"],
             "minutes": minutes, "night": rule, "maghrib_by_month": by_month, "regions": []}
    report = {"official": country["official"], "checked_at": date.today().isoformat(),
              "minutes": minutes, "night": rule, "maghrib_by_month": by_month, "places": places}
    print(f"{code}: minutes {minutes}, night {rule}, maghrib by month {by_month}")
    for place in places:
        print(f"    {place['name']}: " + ", ".join(
            f"{p} {v['min']:+d}..{v['max']:+d}" for p, v in place["app_minus_official"].items()))
    return entry, report


def fixed_tune(code, country, problems):
    """Entry and report for a country a fixed minute tune describes."""
    diffs, places = measure(country)
    never_late = country.get("fajr_never_late", False)
    keep = country.get("keep_calculated", ())
    minutes, residual = tune_and_residual(diffs, code, problems, never_late, keep)
    regions = []
    for entry in places:
        place = entry["place"]
        region_minutes, region_residual = tune_and_residual(
            entry["diffs"], place["name"], problems, never_late, keep)
        for prayer, (low, high) in region_residual.items():
            if prayer in keep or (never_late and prayer == "fajr"):
                continue
            if high - low > MAX_RESIDUAL_SPREAD:
                problems.append(f"{code}/{place['name']} {prayer}: still {low:+d}..{high:+d} min after "
                                "tuning; a constant tune is not enough here")
        regions.append({"name": place["name"], "lat": place["lat"], "lng": place["lng"],
                        "radius_km": REGION_RADIUS_KM, "minutes": region_minutes})
        entry["report"]["tune_minutes"] = region_minutes
        entry["report"]["after_tune_min_max"] = region_residual
    result = {
        "official": country["official"],
        "method": country["method"],
        "school": country["school"],
        "latitude_adjustment": country["latitude_adjustment"],
        "minutes": minutes,
        "regions": regions,
    }
    report = {
        "official": country["official"],
        "checked_at": date.today().isoformat(),
        "country_tune_minutes": minutes,
        "country_after_tune_min_max": residual,
        "places": [entry["report"] for entry in places],
    }
    print(f"{code}: country tune {minutes}")
    print(f"    after tune, worst place (app - official): {residual}")
    for region in regions:
        print(f"    {region['name']}: {region['minutes']}")
    return result, report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--country", help="Only this country code")
    args = parser.parse_args()

    registry = load_json(REGISTRY)["countries"]
    tunes = load_json(TUNE) if TUNE.exists() else {"_version": "1.0.0", "countries": {}}
    before = dict(tunes["countries"])
    adapted = tunes.get("adapted", {})
    adapted_before = dict(adapted)
    problems = []

    for code, country in registry.items():
        if args.country and code != args.country:
            continue
        found = []
        try:
            night = country.get("night_rule")
            entry, report = (adapt if night else fixed_tune)(code, country, found)
        except (Exception, SystemExit) as error:
            found.append(f"{code}: {error}")
        if found:
            # This country keeps what is published; the others still update.
            problems.extend(found)
            continue
        (adapted if night else tunes["countries"])[code] = entry
        REPORTS.mkdir(parents=True, exist_ok=True)
        save_json(REPORTS / f"{code}.json", report)

    changed = tunes["countries"] != before or adapted != adapted_before
    if changed:
        major, minor, patch = (int(p) for p in tunes["_version"].split("."))
        if before or adapted_before:
            tunes["_version"] = f"{major}.{minor}.{patch + 1}"
        tunes["_lastUpdate"] = date.today().isoformat()
    tunes["_comment"] = (
        "Minutes the app adds to Aladhan's times, per country, only when the user's method/school/"
        "latitude adjustment match. Generated by scripts/prayer_check.py from official tables; "
        "see reports/prayer/ for the measurements."
    )
    tunes["countries"] = {k: tunes["countries"][k] for k in sorted(tunes["countries"])}
    if adapted:
        tunes["adapted"] = {k: adapted[k] for k in sorted(adapted)}
    save_json(TUNE, {k: tunes[k] for k in ("_comment", "_version", "_lastUpdate", "countries", "adapted")
                     if k in tunes})
    print("prayer_tune.json", "updated to v" + tunes["_version"] if changed else "unchanged")
    if problems:
        for line in problems:
            print("PROBLEM:", line)
        sys.exit(1)


if __name__ == "__main__":
    main()
