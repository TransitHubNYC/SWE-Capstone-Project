"""Live service alerts from the MTA's open GTFS-Realtime feeds.

    python -m database.mta_realtime             # import alerts once
    python -m database.mta_realtime --loop 60   # import alerts every 60 seconds

Alerts are stored in `service_alerts`; the import job runs on a schedule.

Feeds are Protocol Buffers served from api-endpoint.mta.info. They are turned into plain dicts
(protobuf's JSON mapping) before parsing, so the parsing functions can be tested with hand-made dicts.
If the MTA starts requiring a key, set MTA_API_KEY in .env and it is sent as the x-api-key header.

Arrivals are not covered here yet.
"""
import os
import time
import urllib.request
from datetime import datetime, timezone

from . import queries

BASE_URL = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/"
ALERT_FEEDS = ["camsys%2Fsubway-alerts", "camsys%2Fbus-alerts"]
ALERTS_SOURCE_KEY = "mta_alerts"          # alerts_list() reports freshness under this key
ALERTS_SOURCE = {"name": "MTA GTFS-Realtime service alerts", "stale_after_seconds": 300}

DIRECTIONS = {"N": 0, "S": 1}             # matches routes.directions: 0 = uptown, 1 = downtown



class FeedError(RuntimeError):
    """The MTA feed could not be downloaded or decoded."""


# =============================================================================== FETCHING

def fetch_feed(path):
    """Download one feed and return it as a dict (protobuf JSON mapping, original field names)."""
    try:
        from google.protobuf.json_format import MessageToDict
        from google.transit import gtfs_realtime_pb2
    except ImportError as exc:
        raise FeedError("Install gtfs-realtime-bindings (pip install -r requirements.txt).") from exc
    headers = {"x-api-key": os.environ["MTA_API_KEY"]} if os.getenv("MTA_API_KEY") else {}
    try:
        req = urllib.request.Request(BASE_URL + path, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
        message = gtfs_realtime_pb2.FeedMessage()
        message.ParseFromString(body)
    except Exception as exc:
        raise FeedError(f"{path}: {exc}") from exc
    return MessageToDict(message, preserving_proto_field_name=True)


# =============================================================================== SHARED HELPERS

def _epoch(value):
    """Protobuf JSON writes 64-bit numbers as strings; 0 or missing means 'not set'."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n or None


def _dt(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


def station_id(stop_id):
    """Arrival feeds use platform ids ("127N", "127S"); stops are stored by station ("127")."""
    if stop_id and len(stop_id) > 1 and stop_id[-1] in DIRECTIONS and not stop_id[-2].isalpha():
        return stop_id[:-1]
    return stop_id


def _text(translated):
    """First translation of a GTFS-RT TranslatedString dict, or ''."""
    for t in (translated or {}).get("translation", []):
        if t.get("text"):
            return t["text"].strip()
    return ""


# =============================================================================== ALERTS

EFFECTS = {
    "NO_SERVICE": "cancellation", "REDUCED_SERVICE": "reduced_service", "SIGNIFICANT_DELAYS": "delay",
    "DETOUR": "reroute", "MODIFIED_SERVICE": "reroute", "STOP_MOVED": "reroute",
}
SEVERITY = {"cancellation": "severe", "major_incident": "severe", "delay": "warning", "reroute": "warning",
            "reduced_service": "warning", "skipped_stops": "warning"}


def normalize_alert(entity, at=None):
    """One GTFS-RT feed entity (dict) -> a `service_alerts` document, or None if it has nothing to show."""
    alert = entity.get("alert")
    if not alert:
        return None
    header = _text(alert.get("header_text"))
    if not header:
        return None
    description = _text(alert.get("description_text"))
    at = at or queries.now()

    routes, stops = [], []
    for sel in alert.get("informed_entity", []):
        if sel.get("route_id") and sel["route_id"] not in routes:
            routes.append(sel["route_id"])
        if sel.get("stop_id") and station_id(sel["stop_id"]) not in stops:
            stops.append(station_id(sel["stop_id"]))

    periods = []
    for p in alert.get("active_period", []):
        start = _epoch(p.get("start"))
        end = _epoch(p.get("end"))
        periods.append({"start": _dt(start) if start else at, "end": _dt(end) if end else None})
    if not periods:
        periods = [{"start": at, "end": None}]

    # The MTA puts planned work in ids like "lmm:planned_work:1815"
    is_planned = "planned_work" in entity.get("id", "")
    effect = EFFECTS.get(alert.get("effect"), "other")
    words = (header + " " + description).lower()
    if alert.get("effect") == "ACCESSIBILITY_ISSUE" or "elevator" in words or "escalator" in words:
        effect = "escalator_outage" if "escalator" in words and "elevator" not in words else "elevator_outage"
    elif is_planned and effect in ("other", "reroute"):
        effect = "planned_work"

    doc = {"alert_id": entity["id"], "header": header, "effect": effect,
           "severity": SEVERITY.get(effect, "info"), "is_planned": is_planned,
           "route_ids": routes, "stop_ids": stops, "active_periods": periods}
    if description:
        doc["description"] = description
    return doc


def parse_alerts(feed, at=None):
    """A whole alerts feed (dict) -> list of `service_alerts` documents."""
    docs = [normalize_alert(e, at) for e in feed.get("entity", [])]
    return [d for d in docs if d]


def import_alerts(db, feeds=None, fetch=fetch_feed):
    """Replace the MTA's alerts in `service_alerts` with what the feeds say right now.

    Returns the number of alerts stored. If any feed fails, nothing is deleted (so a bad fetch
    never wipes out alerts riders can still see) and the failure is recorded in `data_sources`.
    """
    try:
        docs = {}
        for path in feeds or ALERT_FEEDS:
            for d in parse_alerts(fetch(path)):
                docs[d["alert_id"]] = d
        fresh = {"source": ALERTS_SOURCE_KEY, "updated_at": queries.now()}
        for d in docs.values():
            db.service_alerts.update_one({"alert_id": d["alert_id"]}, {"$set": {**d, **fresh}}, upsert=True)
        db.service_alerts.delete_many({"source": ALERTS_SOURCE_KEY, "alert_id": {"$nin": list(docs)}})
    except Exception as exc:
        queries.record_source_result(db, ALERTS_SOURCE_KEY, ok=False, error=exc, **ALERTS_SOURCE)
        raise
    queries.record_source_result(db, ALERTS_SOURCE_KEY, ok=True, **ALERTS_SOURCE)
    return len(docs)


# =============================================================================== COMMAND LINE

def main() -> None:
    import argparse

    from .db import get_db

    parser = argparse.ArgumentParser(description="Import live MTA service alerts.")
    parser.add_argument("--loop", type=int, metavar="SECONDS", help="keep running, importing every N seconds")
    args = parser.parse_args()
    db = get_db()
    while True:
        try:
            print(f"  imported {import_alerts(db)} MTA alerts")
        except Exception as exc:          # keep looping; the failure is already recorded in data_sources
            print(f"  alert import failed: {exc}")
            if not args.loop:
                raise
        if not args.loop:
            break
        time.sleep(args.loop)


if __name__ == "__main__":
    main()
