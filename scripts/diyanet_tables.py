"""Publish Diyanet's official daily table for every district of Turkey.

    python3 scripts/diyanet_tables.py                   # all provinces
    python3 scripts/diyanet_tables.py --province SİİRT  # one province

Writes tr/<district id>.json, one row per day:
    "YYYY-MM-DD": [imsak, sunrise, dhuhr, asr, maghrib, isha, hijri day, month, year]
and tr/index.json, which the app uses to turn a province and district name into
an id. Rows already published are kept, so a shrinking page never removes days.
Exit code 1 if any district could not be refreshed.
"""

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, http_json, load_json  # noqa: E402

OUT = ROOT / "tr"
BASE = "https://namazvakitleri.diyanet.gov.tr/tr-TR/"
# Any district page lists every province.
START_ID = "9541"
KEEP_PAST_DAYS = 45

GREGORIAN = ("Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık").split()
HIJRI = ("muharrem safer rebiulevvel rebiulahir cemaziyelevvel cemaziyelahir "
         "recep saban ramazan sevval zilkade zilhicce").split()

ROW = re.compile(
    r"<td>(\d+) (\S+) (\d{4}) \S+</td>\s*<td>(\d+) ([^<\d]+?) (\d{4})</td>\s*"
    + r"\s*".join([r"<td>(\d\d:\d\d)</td>"] * 6)
)
OPTION = re.compile(r'<option[^>]*value="(\d+)"[^>]*>\s*([^<]+?)\s*</option>')


def fold(name):
    """Same folding as the app: Turkish letters to ASCII, letters and digits only."""
    text = name.replace("İ", "i").replace("I", "i").lower()
    text = text.translate(str.maketrans("çğıöşüâîû'’", "cgiosuaiu  "))
    return re.sub(r"[^a-z0-9]", "", text)


def fetch(district_id, attempts=4):
    request = urllib.request.Request(BASE + district_id, headers={"User-Agent": "ezan-data"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return html.unescape(response.read().decode("utf-8"))
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(5 * (attempt + 1))


def fetch_province(state_id):
    """[(district id, name)] of a province, from the list the site itself uses."""
    url = f"{BASE}home/GetRegList?ChangeType=state&CountryId=2&Culture=tr-TR&StateId={state_id}"
    return [(d["IlceID"], d["IlceAdi"]) for d in http_json(url)["StateRegionList"]]


def options(page, select_name):
    block = re.search(rf'<select[^>]*name="{select_name}"[^>]*>(.*?)</select>', page, re.S)
    if not block:
        raise ValueError(f"no <select name={select_name}> on the page; did Diyanet change it?")
    return OPTION.findall(block.group(1))


def parse_days(page):
    days = {}
    for d, month, year, h_day, h_month, h_year, *times in ROW.findall(page):
        day = date(int(year), GREGORIAN.index(month) + 1, int(d))
        hijri_month = HIJRI.index(fold(h_month)) + 1
        if times != sorted(times[:5]) + times[5:]:
            raise ValueError(f"{day}: times are not in order: {times}")
        days[day.isoformat()] = [*times, int(h_day), hijri_month, int(h_year)]
    return days


def check(days, today):
    """A page that parses badly must not be published."""
    for offset in range(2):
        if (today + timedelta(days=offset)).isoformat() not in days:
            raise ValueError(f"table does not cover {today + timedelta(days=offset)}")
    ordered = sorted(days)
    for previous, current in zip(ordered, ordered[1:]):
        if date.fromisoformat(current) - date.fromisoformat(previous) != timedelta(days=1):
            continue
        for a, b in zip(days[previous][:6], days[current][:6]):
            jump = abs((int(a[:2]) * 60 + int(a[3:])) - (int(b[:2]) * 60 + int(b[3:])))
            if min(jump, 1440 - jump) > 6:
                raise ValueError(f"{current}: a time jumps {jump} minutes in one day")


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n",
                    encoding="utf-8")


def publish(district_id, province, district, page, today):
    path = OUT / f"{district_id}.json"
    old = load_json(path)["days"] if path.exists() else {}
    new = parse_days(page)
    check(new, today)
    cutoff = (today - timedelta(days=KEEP_PAST_DAYS)).isoformat()
    days = {k: v for k, v in sorted({**old, **new}.items()) if k >= cutoff}
    write(path, {"id": district_id, "province": province, "district": district, "days": days})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--province", help="Only this province (as Diyanet spells it)")
    parser.add_argument("--delay", type=float, default=0.5, help="Seconds between requests")
    args = parser.parse_args()

    OUT.mkdir(exist_ok=True)
    index_path = OUT / "index.json"
    index = load_json(index_path) if index_path.exists() else {"provinces": {}}
    today = date.today()
    failures = []

    provinces = options(fetch(START_ID), "state")
    if len(provinces) < 81:
        raise SystemExit(f"only {len(provinces)} provinces found; did Diyanet change the page?")
    if args.province:
        provinces = [p for p in provinces if fold(p[1]) == fold(args.province)]
        if not provinces:
            raise SystemExit(f"unknown province {args.province!r}")

    for state_id, province in provinces:
        try:
            listing = fetch_province(state_id)
        except Exception as error:
            failures.append(f"{province}: {error}")
            continue
        districts = {}
        for district_id, district in listing:
            try:
                time.sleep(args.delay)
                publish(district_id, province, district, fetch(district_id), today)
                districts[fold(district)] = district_id
            except Exception as error:
                failures.append(f"{province}/{district} ({district_id}): {error}")
                if (OUT / f"{district_id}.json").exists():
                    districts[fold(district)] = district_id
        if districts:
            index["provinces"][fold(province)] = districts
        print(f"{province}: {len(districts)} districts", flush=True)

    index["provinces"] = dict(sorted(index["provinces"].items()))
    write(index_path, index)
    for failure in failures:
        print("FAILED:", failure)
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
