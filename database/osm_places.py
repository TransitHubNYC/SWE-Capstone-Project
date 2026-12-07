"""Real hotels and local businesses for NYC from OpenStreetMap (free, no key needed).

    python -m database.osm_places     # import once (takes a minute or two)

The data comes from the public Overpass API. Everything is stored in `businesses` with
source "osm". OpenStreetMap has no ratings or prices, so those fields are left out.
Opening hours are stored only when they are simple enough to read with confidence.

Run it once, then again now and then (weekly is plenty). Places are replaced on each run, so
shops that closed disappear. If any download fails, or comes back empty, nothing is deleted or
changed and the failure is recorded in `data_sources`. After the first good import the seed's
fake "sample-..." places are removed.

Please be kind to the free Overpass servers: don't run this in a tight loop.
"""
import json
import re
import urllib.parse
import urllib.request
import time

from pymongo import UpdateOne

from pathlib import Path

from . import queries

SOURCE_KEY = "osm_places"
SOURCE = {"name": "OpenStreetMap hotels and businesses", "stale_after_seconds": 14 * 24 * 3600}
SAMPLE_PREFIX = "sample-"                # external ids made by seed.py

ENDPOINTS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
USER_AGENT = "TransitHubNYC-student-project/1.0 (capstone; OpenStreetMap importer)"
NYC_BOX = "40.49,-74.27,40.92,-73.68"    # south,west,north,east: the five boroughs
CACHE_DIR = Path(__file__).resolve().parent.parent / ".osm_cache"
CACHE_MAX_AGE = 24 * 3600        # reuse a downloaded group for a day
# One download per group, so a single huge request can't time out the whole import.
GROUPS = {
    "lodging": '["tourism"~"^(hotel|hostel|motel|guest_house)$"]',
    "food": '["amenity"~"^(restaurant|fast_food|cafe)$"]',
    "sights": '["tourism"~"^(attraction|museum|gallery)$"]',
}

# (OSM tag, OSM value) -> our category
CATEGORY = {
    ("tourism", "hotel"): "hotel", ("tourism", "hostel"): "hostel", ("tourism", "motel"): "motel",
    ("tourism", "guest_house"): "bnb",
    ("amenity", "restaurant"): "restaurant", ("amenity", "fast_food"): "restaurant", ("amenity", "cafe"): "cafe",
    ("amenity", "pharmacy"): "pharmacy", ("amenity", "atm"): "atm",
    ("tourism", "attraction"): "attraction", ("tourism", "museum"): "attraction", ("tourism", "gallery"): "attraction",
    ("leisure", "park"): "park",
    ("shop", "supermarket"): "grocery", ("shop", "convenience"): "grocery", ("shop", "greengrocer"): "grocery",
    ("shop", "mall"): "shopping", ("shop", "department_store"): "shopping",
}
LODGING = {"hotel", "hostel", "motel", "bnb"}


class FeedError(RuntimeError):
    """OpenStreetMap data could not be downloaded or understood."""


# =============================================================================== FETCHING

def overpass_query(group):
    """The Overpass query for one group: named-or-not places inside the NYC box, with a centre point for areas."""
    return f"[out:json][timeout:120];nwr{GROUPS[group]}({NYC_BOX});out center tags;"


def fetch_group(group):
    """One group's OSM elements: from the disk cache if fresh, else downloaded (with retries)."""
    path = CACHE_DIR / f"{group}.json"
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_MAX_AGE:
        print(f"    {group}: using cached download")
        return json.loads(path.read_text(encoding="utf-8"))
    body = urllib.parse.urlencode({"data": overpass_query(group)}).encode()
    last = None
    for attempt in range(5):
        for url in ENDPOINTS:
            try:
                req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=180) as resp:
                    data = resp.read()
                try:
                    elements = json.loads(data)["elements"]
                except ValueError:
                    raise RuntimeError(f"not JSON: {data[:150]!r}")
                CACHE_DIR.mkdir(exist_ok=True)
                path.write_text(json.dumps(elements), encoding="utf-8")
                time.sleep(10)
                return elements
            except Exception as exc:
                last = exc
                print(f"    {group}: attempt {attempt + 1} failed: {exc}")
        time.sleep(30 * (attempt + 1))
    raise FeedError(f"{group}: {last}") from last


# =============================================================================== OPENING HOURS

DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
_DAY = "(?:Mo|Tu|We|Th|Fr|Sa|Su)"
_DAYSPEC = rf"{_DAY}(?:-{_DAY})?(?:,{_DAY}(?:-{_DAY})?)*"
_TIME = r"\d{1,2}:\d\d"
_RANGES = rf"{_TIME}-{_TIME}(?:,\s*{_TIME}-{_TIME})*"
_RULE = re.compile(rf"^(?:({_DAYSPEC})\s+)?({_RANGES}|off|closed)$", re.I)


def _days(spec):
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        start = DAYS.index(a)
        end = DAYS.index(b) if b else start
        i = start
        while True:                       # "Sa-Mo" wraps around the weekend
            out.append(i)
            if i == end:
                break
            i = (i + 1) % 7
    return out


def _hm(text):
    h, m = text.split(":")
    if int(h) > 24 or int(m) > 59 or (int(h) == 24 and int(m) > 0):
        return None
    return "23:59" if (int(h), int(m)) == (24, 0) else f"{int(h):02d}:{m}"


def parse_hours(text):
    """OSM opening_hours -> our [{day, open, close}] list (0 = Monday). Returns [] when unsure.

    Understands the common forms: "24/7", "Mo-Fr 09:00-17:00; Sa 10:00-14:00", "Mo-Su 08:00-22:00",
    "Mo-Sa 11:00-15:00,17:00-23:00" and "Su off". Anything else (holidays, sunrise, week numbers...)
    gives [] so the app says nothing about whether the place is open, instead of guessing."""
    if not isinstance(text, str) or not text.strip():
        return []
    text = text.strip()
    if text == "24/7":
        return [{"day": d, "open": "00:00", "close": "23:59"} for d in range(7)]
    per_day = {}
    for rule in text.split(";"):
        m = _RULE.match(rule.strip())
        if not m:
            return []
        spec, times = m.group(1), m.group(2)
        days = _days(spec) if spec else range(7)
        if times.lower() in ("off", "closed"):
            for d in days:
                per_day.pop(d, None)
            continue
        ranges = []
        for r in re.split(r",\s*", times):
            a, b = r.split("-")
            a, b = _hm(a), _hm(b)
            if not a or not b or a == b:
                return []
            ranges.append((a, b))
        for d in days:
            per_day[d] = ranges           # a later rule for the same day replaces the earlier one
    return [{"day": d, "open": a, "close": b} for d in sorted(per_day) for a, b in per_day[d]]


# =============================================================================== PARSING

def _first(tags, *keys):
    for k in keys:
        v = tags.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def category_of(tags):
    for key in ("tourism", "amenity", "leisure", "shop"):
        cat = CATEGORY.get((key, tags.get(key)))
        if cat:
            return cat
    return None


def normalize_element(el, at=None):
    """One OSM element -> a `businesses` document, or None if it can't be used.

    Skipped: places with no name (ATMs may use their bank's name), no location, or no category we show."""
    tags = el.get("tags") or {}
    category = category_of(tags)
    if not category or "type" not in el or "id" not in el:
        return None
    name = _first(tags, "name")
    if not name and category == "atm":
        name = _first(tags, "operator", "brand")
        name = f"{name} ATM" if name else None
    if not name:
        return None
    point = el if "lat" in el else el.get("center") or {}
    try:
        lat, lon = float(point["lat"]), float(point["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    doc = {
        "name": name, "category": category, "is_lodging": category in LODGING,
        "location": {"type": "Point", "coordinates": [lon, lat]},
        "hours": parse_hours(tags.get("opening_hours")),
        "source": "osm", "external_id": f"{el['type']}/{el['id']}", "updated_at": at or queries.now(),
    }
    street = _first(tags, "addr:street")
    number = _first(tags, "addr:housenumber")
    if street:
        doc["address"] = f"{number} {street}" if number else street
        if _first(tags, "addr:city"):
            doc["address"] += f", {_first(tags, 'addr:city')}"
    hood = _first(tags, "addr:suburb", "addr:neighbourhood", "is_in:suburb")
    if hood:
        doc["neighborhood"] = hood
    phone = _first(tags, "phone", "contact:phone")
    if phone:
        doc["phone"] = phone
    website = _first(tags, "website", "contact:website")
    if website:
        doc["website"] = website
    return doc


def parse_elements(elements, at=None):
    """List of OSM elements -> `businesses` documents (one per place, even if returned twice)."""
    docs = {}
    for el in elements:
        d = normalize_element(el, at)
        if d:
            docs[d["external_id"]] = d
    return list(docs.values())


# =============================================================================== IMPORT

def _upsert_many(coll, docs, batch=1000):
    """Insert or update the places in batches (a whole city is tens of thousands of documents)."""
    for i in range(0, len(docs), batch):
        coll.bulk_write([UpdateOne({"source": d["source"], "external_id": d["external_id"]}, {"$set": d}, upsert=True)
                         for d in docs[i:i + batch]], ordered=False)


def import_places(db, fetch=fetch_group, log=print):
    """Replace the OSM places in `businesses` with what OpenStreetMap says right now.

    Returns the number of places stored. Raises (and records the failure) if any download fails
    or nothing usable comes back, leaving the old data untouched."""
    try:
        started = queries.now()
        elements = []
        for group in GROUPS:
            got = fetch(group)
            log(f"  downloaded {len(got):>6} {group}")
            elements += got
        docs = parse_elements(elements, at=started)
        if not docs:
            raise FeedError("OpenStreetMap returned no usable places")
        _upsert_many(db.businesses, docs)
        db.businesses.delete_many({"source": "osm", "updated_at": {"$lt": started}})                # closed or removed
        db.businesses.delete_many({"external_id": {"$regex": "^" + SAMPLE_PREFIX}})                  # the seed's fake places
    except Exception as exc:
        queries.record_source_result(db, SOURCE_KEY, ok=False, error=exc, **SOURCE)
        raise
    queries.record_source_result(db, SOURCE_KEY, ok=True, **SOURCE)
    return len(docs)


# =============================================================================== COMMAND LINE

def main() -> None:
    from .db import get_db

    count = import_places(get_db())
    print(f"  imported {count} places from OpenStreetMap")


if __name__ == "__main__":
    main()
