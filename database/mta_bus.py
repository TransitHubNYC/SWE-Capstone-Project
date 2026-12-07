"""Import NYC bus stops and routes from the MTA's static GTFS feeds.

    python -m database.mta_bus             # download the six bus feeds and upsert into stops + routes

Stops go into `stops` and routes into `routes`, both with mode "bus" and agency "MTABUS" (not "NYCT":
the subway importer owns that agency and deletes anything of it that isn't a subway station).
There is one feed per borough plus one for the MTA Bus Company. They share stop ids, and a few
stops (borough borders) show up in more than one feed, so the feeds are merged before anything
is written: a failed download changes nothing. Bus ids are kept as the feed has them ("M15",
"401234"); they don't clash with subway or LIRR ids ("lirr-" prefix).
No API key needed: the key from MTA Bus Time is only for real-time data.
Safe to run again: it upserts, and removes bus stops that are no longer in the feeds.
Built on the LIRR importer, which has the shared file-reading and line-drawing helpers.
"""
import re
import zipfile
from collections import defaultdict

from . import mta_lirr, queries

BASE_URL = "https://rrgtfsfeeds.s3.amazonaws.com/"
FEED_FILES = ["gtfs_bx.zip", "gtfs_b.zip", "gtfs_m.zip", "gtfs_q.zip", "gtfs_si.zip", "gtfs_busco.zip"]
SOURCE_KEY = "mta_bus_gtfs"
# The bus schedule only changes a few times a year, so it's only "stale" after a month without an import
SOURCE_INFO = {"name": "MTA bus GTFS (stops and routes)", "stale_after_seconds": 30 * 24 * 3600}
AGENCY = "MTABUS"


def _route_order(route_id):
    """B1 B2 B9 B10 ... (not B1 B10 B2): letters first, then the number."""
    m = re.match(r"([A-Za-z]*)(\d*)(.*)", route_id)
    return m.group(1).upper(), int(m.group(2) or 0), m.group(3)


def parse_feed(zf: zipfile.ZipFile):
    """Turn one bus GTFS zip into (stops, routes) documents ready for MongoDB."""
    rows = mta_lirr._rows
    trip_route, trip_shape = {}, {}
    for t in rows(zf, "trips.txt"):
        trip_route[t["trip_id"]] = t["route_id"]
        trip_shape[t["trip_id"]] = t.get("shape_id") or None

    routes_at_stop = defaultdict(set)
    stops_on_shape = defaultdict(set)
    for st in rows(zf, "stop_times.txt"):
        trip = st["trip_id"]
        if trip not in trip_route:
            continue  # stop time for a trip that isn't in trips.txt
        routes_at_stop[st["stop_id"]].add(trip_route[trip])
        if trip_shape[trip]:
            stops_on_shape[trip_shape[trip]].add(st["stop_id"])

    shape_points = defaultdict(list)
    for p in rows(zf, "shapes.txt"):
        shape_points[p["shape_id"]].append((int(p["shape_pt_sequence"]), float(p["shape_pt_lon"]), float(p["shape_pt_lat"])))
    shapes_of_route = defaultdict(set)
    for trip, shape in trip_shape.items():
        if shape in shape_points:
            shapes_of_route[trip_route[trip]].add(shape)

    stops = []
    for s in rows(zf, "stops.txt"):
        if s["stop_id"] not in routes_at_stop:
            continue  # not served by any trip
        stops.append({
            "stop_id": s["stop_id"], "name": s["stop_name"], "mode": "bus", "agency": AGENCY,
            "location": {"type": "Point", "coordinates": [float(s["stop_lon"]), float(s["stop_lat"])]},
            "route_ids": sorted(routes_at_stop[s["stop_id"]], key=_route_order),
            "wheelchair_accessible": s.get("wheelchair_boarding") == "1",
        })

    routes = []
    served = set(trip_route.values())
    for r in rows(zf, "routes.txt"):
        if r["route_id"] not in served:
            continue
        doc = {
            "route_id": r["route_id"], "short_name": r.get("route_short_name") or r["route_id"],
            "long_name": r.get("route_long_name", ""), "mode": "bus", "agency": AGENCY,
            "color": "#" + (r.get("route_color") or "0039A6").upper(),
            "text_color": "#" + (r.get("route_text_color") or "FFFFFF").upper(),
        }
        # a route has hundreds of shapes (one per trip pattern); keep the few that cover every stop
        lines = [mta_lirr._simplify([(lon, lat) for _, lon, lat in sorted(shape_points[sid])])
                 for sid in mta_lirr._covering_shapes(shapes_of_route[r["route_id"]], shape_points, stops_on_shape)]
        if lines:
            doc["shape"] = {"type": "MultiLineString", "coordinates": lines}
        routes.append(doc)
    return stops, routes


def merge(parsed):
    """Combine the per-feed (stops, routes) results: a stop in two feeds keeps all its routes."""
    stops, routes = {}, {}
    for feed_stops, feed_routes in parsed:
        for s in feed_stops:
            if s["stop_id"] in stops:
                have = stops[s["stop_id"]]
                have["route_ids"] = sorted(set(have["route_ids"]) | set(s["route_ids"]), key=_route_order)
            else:
                stops[s["stop_id"]] = s
        for r in feed_routes:
            if r["route_id"] not in routes or ("shape" in r and "shape" not in routes[r["route_id"]]):
                routes[r["route_id"]] = r
    return (sorted(stops.values(), key=lambda d: (d["name"], d["stop_id"])),
            sorted(routes.values(), key=lambda d: _route_order(d["route_id"])))


def import_bus(db, zips):
    """Upsert bus stops and routes from an iterable of GTFS zips, drop stops that left the feeds,
    and record feed health. Nothing is written unless every feed was read."""
    try:
        stops, routes = merge(parse_feed(zf) for zf in zips)
        fresh = {"source": SOURCE_KEY, "updated_at": queries.now()}
        mta_lirr._upsert(db.stops, "stop_id", [{**s, **fresh} for s in stops])
        mta_lirr._upsert(db.routes, "route_id", [{**r, **fresh} for r in routes])
        db.stops.delete_many({"agency": AGENCY, "stop_id": {"$nin": [s["stop_id"] for s in stops]}})
        db.routes.delete_many({"agency": AGENCY, "route_id": {"$nin": [r["route_id"] for r in routes]}})
    except Exception as exc:
        queries.record_source_result(db, SOURCE_KEY, ok=False, error=exc, **SOURCE_INFO)
        raise
    queries.record_source_result(db, SOURCE_KEY, ok=True, **SOURCE_INFO)
    return len(stops), len(routes)


def _download_all():
    for name in FEED_FILES:
        print(f"  downloading {name} ...", flush=True)
        yield mta_lirr.download(BASE_URL + name)


def main() -> None:
    from .db import get_db

    n_stops, n_routes = import_bus(get_db(), _download_all())
    print(f"  imported {n_stops} bus stops and {n_routes} routes")


if __name__ == "__main__":
    main()
