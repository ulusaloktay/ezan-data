"""Official prayer-time tables, one fetcher per source.

Each fetcher takes a place from registry/prayer_sources.json and returns
{date: {"fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"}} with times as
minutes after midnight, local time.
"""

import html
import json
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

from common import http_json

PRAYERS = ("fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha")


def minutes(text):
    hours, mins = text.strip()[:5].split(":")
    return int(hours) * 60 + int(mins)


TR_MONTHS = {
    "Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6,
    "Temmuz": 7, "Ağustos": 8, "Eylül": 9, "Ekim": 10, "Kasım": 11, "Aralık": 12,
}
DIYANET_ROW = re.compile(
    r"<td>(\d+) (\S+) (\d{4}) \S+</td>\s*<td>[^<]*</td>\s*"
    + r"\s*".join([r"<td>(\d\d:\d\d)</td>"] * 6)
)


def diyanet(place):
    """Diyanet's yearly table for a city (today onwards). İmsak in Diyanet = fajr."""
    url = f"https://namazvakitleri.diyanet.gov.tr/tr-TR/{place['id']}"
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ezan-data)"})
    with urllib.request.urlopen(request, timeout=60) as response:
        page = html.unescape(response.read().decode("utf-8"))
    table = {}
    for day, month, year, *times in DIYANET_ROW.findall(page):
        table[date(int(year), TR_MONTHS[month], int(day))] = dict(zip(PRAYERS, map(minutes, times)))
    return table


MS_MONTHS = {
    "Jan": 1, "Feb": 2, "Mac": 3, "Apr": 4, "Mei": 5, "Jun": 6,
    "Jul": 7, "Ogos": 8, "Sep": 9, "Okt": 10, "Nov": 11, "Dis": 12,
}


def jakim(place):
    """JAKIM e-Solat yearly table for a zone. Uses subuh (fajr), not the 10-minute-earlier imsak."""
    url = f"https://www.e-solat.gov.my/index.php?r=esolatApi/takwimsolat&period=year&zone={place['id']}"
    data = http_json(url)
    if data.get("status") != "OK!":
        raise RuntimeError(f"JAKIM {place['id']}: {data.get('status')}")
    table = {}
    for row in data["prayerTime"]:
        day, month, year = row["date"].split("-")
        table[date(int(year), MS_MONTHS[month], int(day))] = {
            "fajr": minutes(row["fajr"]), "sunrise": minutes(row["syuruk"]),
            "dhuhr": minutes(row["dhuhr"]), "asr": minutes(row["asr"]),
            "maghrib": minutes(row["maghrib"]), "isha": minutes(row["isha"]),
        }
    return table


def kemenag(place):
    """Kemenag (Indonesia) tables for a city, one year, as served by api.myquran.com."""
    table = {}
    for month in range(1, 13):
        url = f"https://api.myquran.com/v2/sholat/jadwal/{place['id']}/{KEMENAG_YEAR}/{month:02d}"
        for row in http_json(url)["data"]["jadwal"]:
            table[date.fromisoformat(row["date"])] = dict(zip(PRAYERS, map(minutes, (
                row["subuh"], row["terbit"], row["dzuhur"], row["ashar"], row["maghrib"], row["isya"]))))
    return table


KEMENAG_YEAR = 2027


def muis(place):
    """MUIS (Singapore) table from data.gov.sg: the latest year published."""
    url = ("https://data.gov.sg/api/action/datastore_search"
           f"?resource_id={place['id']}&limit=366&sort=Date%20desc")
    table = {}
    for row in http_json(url)["result"]["records"]:
        values = [minutes(row[k]) for k in ("Subuh", "Syuruk", "Zohor", "Asar", "Maghrib", "Isyak")]
        # Afternoon times are usually written in 24-hour form, but not always.
        values[2:] = [v + 720 if v < 11 * 60 else v for v in values[2:]]
        table[date.fromisoformat(row["Date"])] = dict(zip(PRAYERS, values))
    return table


def parse_habous(script, city):
    """One month of Morocco's Ministry of Habous data file (data/horaires-YYYY-MM.js)."""
    data = json.loads(script[script.index("push(") + 5:script.rindex(")")])
    for town in data["villes"]:
        if town["c"] == city:
            return {date(data["annee"], data["mois"], day): dict(zip(PRAYERS, map(minutes, row)))
                    for day, row in enumerate(town["h"], 1)}
    raise RuntimeError(f"Habous: no city {city}")


def habous(place):
    """Morocco: every month the ministry's home page currently publishes."""
    def get(path):
        request = urllib.request.Request("https://www.habous.gov.ma/" + path,
                                         headers={"User-Agent": "Mozilla/5.0 (ezan-data)"})
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read().decode("utf-8")

    files = sorted(set(re.findall(r"data/horaires-\d{4}-\d\d\.js", get(""))))
    table = {}
    for name in files:
        table.update(parse_habous(get(name), int(place["id"])))
    return table


def parse_muftyat(payload):
    return {date.fromisoformat(row["Date"]): {p: minutes(row[p]) for p in PRAYERS}
            for row in payload["result"]}


def muftyat(place):
    """Spiritual Administration of Muslims of Kazakhstan: the year at the place's coordinates."""
    return parse_muftyat(http_json(
        f"https://api.muftyat.kz/prayer-times/{date.today().year}/{place['lat']}/{place['lng']}"))


MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def parse_acju(text, year, school):
    """`pdftotext -layout` output of one ACJU zone PDF (both Asr columns are printed)."""
    table = {}
    for line in text.splitlines():
        row = re.match(r"\s*(\d+)-([A-Z][a-z]{2})\s+(.*)", line)
        if not row:
            continue
        found = re.findall(r"(\d+):(\d\d)\s*([AP]M)", row[3])
        if len(found) != 7:
            raise RuntimeError(f"ACJU: unreadable row {line.strip()!r}")
        t = [int(h) % 12 * 60 + int(m) + (720 if half == "PM" else 0) for h, m, half in found]
        values = (t[0], t[1], t[2], t[4] if school else t[3], t[5], t[6])
        try:
            day = date(year, MONTHS_EN.index(row[2]) + 1, int(row[1]))
        except ValueError:  # the PDFs are perpetual: 29 February in a common year
            continue
        table[day] = dict(zip(PRAYERS, values))
    return table


def acju(place):
    """All Ceylon Jamiyyathul Ulama: the zone PDF currently on the prayer-times page.

    place["id"] is the file's zone name (e.g. "Colombo"). Needs poppler's pdftotext.
    """
    def get(url):
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ezan-data)"})
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()

    page = get("https://www.acju.lk/prayer-times/").decode("utf-8")
    pattern = rf"https://www\.acju\.lk/wp-content/uploads/(\d{{4}})/[^\"']*{place['id']}[^\"']*\.pdf"
    table = {}
    for match in {m.group(0): m for m in re.finditer(pattern, page)}.values():
        with tempfile.NamedTemporaryFile(suffix=".pdf") as pdf:
            pdf.write(get(match.group(0)))
            pdf.flush()
            text = subprocess.check_output(["pdftotext", "-q", "-layout", pdf.name, "-"]).decode("utf-8")
        table.update(parse_acju(text, int(match.group(1)), place["school"]))
    return table


def day_in_order(values):
    """The six times as a prayer day, or None when columns were read in the wrong order."""
    windows = ((180, 420), (270, 480), (660, 810), (840, 1020), (990, 1200), (1080, 1320))
    if all(low <= v <= high for v, (low, high) in zip(values, windows)):
        return dict(zip(PRAYERS, values))
    return None


def parse_szgmc(text):
    """`pdftotext -layout` output of the Sheikh Zayed Grand Mosque Center's Hijri calendar.

    The pages read right to left: isha maghrib asr dhuhr sunrise fajr, then the date.
    """
    text = re.sub("[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", text)
    table = {}
    for row in re.finditer(r"(\d{1,2}:\d\d)\s+" * 6 + r"(20\d\d)/(\d\d)/(\d\d)", text):
        isha, maghrib, asr, dhuhr, sunrise, fajr = (minutes(row[i]) for i in range(1, 7))
        values = [fajr, sunrise, dhuhr] + [v + 720 if v < 720 else v for v in (asr, maghrib, isha)]
        day = day_in_order(values)
        if day:
            table[date(int(row[7]), int(row[8]), int(row[9]))] = day
    return table


def szgmc(place):
    """UAE: Abu Dhabi times from the centre's yearly Hijri calendar PDFs. Needs pdftotext."""
    name = urllib.parse.quote("كتاب التقويم الهجري لعام")
    table = {}
    for year in range(1447, 1451):
        request = urllib.request.Request(f"https://szgmc.gov.ae/Ftp/{name}%20{year}.pdf",
                                         headers={"User-Agent": "Mozilla/5.0 (ezan-data)"})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                body = response.read()
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
            continue
        with tempfile.NamedTemporaryFile(suffix=".pdf") as pdf:
            pdf.write(body)
            pdf.flush()
            text = subprocess.check_output(["pdftotext", "-q", "-layout", pdf.name, "-"]).decode("utf-8")
        table.update(parse_szgmc(text))
    return table


def parse_mara(page, region):
    """One region's row of the Omani calendar page for one day (12-hour clock)."""
    for row in re.findall(r"<tr.*?</tr>", page, re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) == 7 and cells[0] == region:
            t = [minutes(c) for c in cells[1:]]
            return day_in_order(t[:2] + [t[2] + 720 if t[2] < 600 else t[2]] + [v + 720 for v in t[3:]])
    return None


# The Omani page answers one day per request, so the year is sampled.
MARA_STEP_DAYS = 5
_mara_pages = {}


def mara(place):
    """Ministry of Endowments and Religious Affairs of Oman: the coming year, sampled.

    place["id"] is the region's Arabic name as the page prints it.
    """
    table = {}
    for offset in range(0, 366, MARA_STEP_DAYS):
        day = date.today() + timedelta(days=offset)
        if day not in _mara_pages:
            form = urllib.parse.urlencode({"year": day.year, "month": day.month, "day": day.day}).encode()
            request = urllib.request.Request("https://www.mara.gov.om/arabic/calendar_page3.asp", form,
                                             {"User-Agent": "Mozilla/5.0 (ezan-data)"})
            with urllib.request.urlopen(request, timeout=60) as response:
                _mara_pages[day] = response.read().decode("utf-8", "replace")
            time.sleep(0.3)
        values = parse_mara(_mara_pages[day], place["id"])
        if values:
            table[day] = values
    return table


FETCHERS = {"diyanet": diyanet, "jakim": jakim, "kemenag": kemenag, "muis": muis, "habous": habous,
            "muftyat": muftyat, "acju": acju, "szgmc": szgmc, "mara": mara}

ALADHAN_KEYS = {"fajr": "Fajr", "sunrise": "Sunrise", "dhuhr": "Dhuhr",
                "asr": "Asr", "maghrib": "Maghrib", "isha": "Isha"}


def aladhan(place, country, year, month):
    """What the app shows (before any tune) for a place and month."""
    url = (
        f"https://api.aladhan.com/v1/calendar/{year}/{month}?latitude={place['lat']}"
        f"&longitude={place['lng']}&method={country['method']}&school={country['school']}"
        f"&adjustment=0&latitudeAdjustmentMethod={country['latitude_adjustment']}"
    )
    table = {}
    for row in http_json(url)["data"]:
        day, mon, yr = (int(p) for p in row["date"]["gregorian"]["date"].split("-"))
        table[date(yr, mon, day)] = {p: minutes(row["timings"][k]) for p, k in ALADHAN_KEYS.items()}
    return table
