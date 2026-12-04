"""Live Citi Bike stations from the public GBFS feeds (no key needed).

    python -m database.citibike_gbfs             # import stations once
    python -m database.citibike_gbfs --loop 60   # import every 60 seconds

Two feeds are joined on station_id: station_information (name, location, capacity) and
station_status (bikes, e-bikes, docks, and whether the station is renting or returning).
Stations are stored in `bike_stations`; the nearby-bikes API reads them from there.

If either feed fails, or comes back empty, nothing is deleted or changed (so riders never see
an empty map because of one bad download) and the failure is recorded in `data_sources`.
After the first good import the seed's fake "sample-..." stations are removed.
"""
import json
import time
import urllib.request
from datetime import datetime, timezone

from pymongo import UpdateOne

from . import queries

BASE_URL = "https://gbfs.citibikenyc.com/gbfs/en/"
SOURCE_KEY = "citibike_gbfs"             # nearby_bike_stations() reports freshness under this key
SOURCE = {"name": "Citi Bike GBFS station status", "stale_after_seconds": 120}
SAMPLE_PREFIX = "sample-"                # station ids made by seed.py


class FeedError(RuntimeError):
    """A Citi Bike feed could not be downloaded or understood."""


# =============================================================================== FETCHING

def fetch_json(name):
    """Download one GBFS feed ("station_information" or "station_status") and return its stations list."""
    try:
        with urllib.request.urlopen(f"{BASE_URL}{name}.json", timeout=20) as resp:
            body = json.load(resp)
        return body["data"]["stations"]
    except Exception as exc:
        raise FeedError(f"{name}: {exc}") from exc


# =============================================================================== PARSING

def _epoch(value):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(n, tz=timezone.utc) if n > 946684800 else None   # ignore placeholder dates before 2000


def _count(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def normalize_station(info, status, at=None):
    """One station_information entry + its station_status entry -> a `bike_stations` document.

    Returns None if the station has no id, name or usable location. A station with no status
    entry is stored as offline, so the app never shows bikes or docks it can't vouch for."""
    try:
        sid = str(info["station_id"])
        name = info["name"]
        lat, lon = float(info["lat"]), float(info["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    status = status or {}
    renting, returning = bool(status.get("is_renting")), bool(status.get("is_returning"))
    if not status:
        state = "offline"
    elif not status.get("is_installed", 1):
        state = "out_of_service"
    elif renting or returning:
        state = "active"
    else:
        state = "offline"

    doc = {
        "station_id": sid, "name": name,
        "location": {"type": "Point", "coordinates": [lon, lat]},
        "capacity": _count(info.get("capacity")),
        "bikes_available": _count(status.get("num_bikes_available")),
        "ebikes_available": _count(status.get("num_ebikes_available")),
        "docks_available": _count(status.get("num_docks_available")),
        "status": state, "is_renting": renting, "is_returning": returning,
        "source": SOURCE_KEY, "updated_at": at or queries.now(),
    }
    reported = _epoch(status.get("last_reported"))
    if reported:
        doc["last_reported"] = reported
    return doc


def parse_stations(information, statuses, at=None):
    """Join the two feeds on station_id -> list of `bike_stations` documents."""
    by_id = {str(s.get("station_id")): s for s in statuses}
    docs = [normalize_station(i, by_id.get(str(i.get("station_id"))), at) for i in information]
    return [d for d in docs if d]


# =============================================================================== IMPORT

def _upsert_many(coll, docs):
    """Insert or update every station in one round trip (the same approach seed.py uses)."""
    coll.bulk_write([UpdateOne({"station_id": d["station_id"]}, {"$set": d}, upsert=True) for d in docs],
                    ordered=False)


def import_stations(db, fetch=fetch_json):
    """Replace Citi Bike's stations in `bike_stations` with what the feeds say right now.

    Returns the number of stations stored. Raises (and records the failure) if a feed fails
    or returns no usable stations, leaving the old data untouched."""
    try:
        docs = parse_stations(fetch("station_information"), fetch("station_status"))
        if not docs:
            raise FeedError("the feeds contained no usable stations")
        _upsert_many(db.bike_stations, docs)
        keep = [d["station_id"] for d in docs]
        db.bike_stations.delete_many({"source": SOURCE_KEY, "station_id": {"$nin": keep}})
        db.bike_stations.delete_many({"station_id": {"$regex": "^" + SAMPLE_PREFIX}})   # the seed's fake stations
    except Exception as exc:
        queries.record_source_result(db, SOURCE_KEY, ok=False, error=exc, **SOURCE)
        raise
    queries.record_source_result(db, SOURCE_KEY, ok=True, **SOURCE)
    return len(docs)


# =============================================================================== COMMAND LINE

def main() -> None:
    import argparse

    from .db import get_db

    parser = argparse.ArgumentParser(description="Import live Citi Bike stations.")
    parser.add_argument("--loop", type=int, metavar="SECONDS", help="keep running, importing every N seconds")
    args = parser.parse_args()
    db = get_db()
    while True:
        try:
            print(f"  imported {import_stations(db)} Citi Bike stations")
        except Exception as exc:          # keep looping; the failure is already recorded in data_sources
            print(f"  Citi Bike import failed: {exc}")
            if not args.loop:
                raise
        if not args.loop:
            break
        time.sleep(args.loop)


if __name__ == "__main__":
    main()
