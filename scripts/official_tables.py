"""Publish official daily tables for places where calculated times are wrong.

    python3 scripts/official_tables.py

Reads registry/official_tables.json and writes tables/<id>.json, one row per day:
    "YYYY-MM-DD": [imsak, sunrise, dhuhr, asr, maghrib, isha]
and tables/places.json, which the app uses to find the table near the user.
A table only holds for its own city, so the app uses it within RADIUS_KM.
Rows already published are kept. Exit code 1 if any place could not be refreshed.
"""

import re
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load_json  # noqa: E402
import diyanet_tables as diyanet  # noqa: E402

OUT = ROOT / "tables"
REGISTRY = ROOT / "registry" / "official_tables.json"
RADIUS_KM = 40
TAJIKISTAN_URL = "https://shuroiulamo.tj/tj/namaz"


def parse_tajikistan(page):
    """Columns after the two dates: fajr-sunrise, dhuhr, asr, disliked time, maghrib, isha.
    Each is a "start - end" range."""
    days = {}
    for row in re.findall(r"<tr\b.*?</tr>", page, re.S):
        cells = [c.strip() for c in re.findall(r"<td>(.*?)</td>", row, re.S)]
        if len(cells) != 9:
            continue
        day = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", cells[1])
        ranges = [re.findall(r"\b\d\d:\d\d\b", c) for c in cells[3:]]
        if not day or any(len(r) != 2 for r in ranges):
            continue
        times = [ranges[0][0], ranges[0][1], ranges[1][0], ranges[2][0],
                 ranges[4][0], ranges[5][0]]
        key = date(int(day[3]), int(day[2]), int(day[1])).isoformat()
        if times != sorted(times):
            raise ValueError(f"{key}: times are not in order: {times}")
        days[key] = times
    return days


def tajikistan(place):
    request = urllib.request.Request(TAJIKISTAN_URL, headers={"User-Agent": "ezan-data"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return parse_tajikistan(response.read().decode("utf-8"))


def diyanet_city(place):
    days = diyanet.parse_days(diyanet.fetch(place["source_id"]))
    return {key: row[:6] for key, row in days.items()}


SOURCES = {"tajikistan": tajikistan, "diyanet": diyanet_city}


def check(days, today):
    """A page that parses badly must not be published."""
    if today.isoformat() not in days:
        raise ValueError(f"table does not cover {today}")
    ordered = sorted(days)
    for previous, current in zip(ordered, ordered[1:]):
        if date.fromisoformat(current) - date.fromisoformat(previous) != timedelta(days=1):
            continue
        for a, b in zip(days[previous], days[current]):
            jump = abs((int(a[:2]) * 60 + int(a[3:])) - (int(b[:2]) * 60 + int(b[3:])))
            jump = min(jump, 1440 - jump)
            # Far north a day moves a time by a few minutes, plus an hour when clocks change.
            if jump > 8 and not 52 <= jump <= 68:
                raise ValueError(f"{current}: a time jumps {jump} minutes in one day")


def publish(out, place, new, today):
    check(new, today)
    path = out / f"{place['id']}.json"
    old = load_json(path)["days"] if path.exists() else {}
    cutoff = (today - timedelta(days=diyanet.KEEP_PAST_DAYS)).isoformat()
    days = {k: v for k, v in sorted({**old, **new}.items()) if k >= cutoff}
    diyanet.write(path, {"id": place["id"], "name": place["name"], "days": days})


def write_places(out, places):
    listed = [{**{k: p[k] for k in ("id", "country", "lat", "lng")}, "km": RADIUS_KM}
              for p in places if (out / f"{p['id']}.json").exists()]
    diyanet.write(out / "places.json", {"places": listed})


def main():
    places = load_json(REGISTRY)["places"]
    OUT.mkdir(exist_ok=True)
    today = date.today()
    failures = []
    for place in places:
        try:
            publish(OUT, place, SOURCES[place["source"]](place), today)
            print(f"{place['id']}: ok", flush=True)
        except Exception as error:
            failures.append(f"{place['id']}: {error}")
        time.sleep(0.5)
    write_places(OUT, places)
    for failure in failures:
        print("FAILED:", failure)
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
