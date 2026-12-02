"""Import NYC subway stations and lines from the MTA's static GTFS feed.

    python -m database.mta_subway          # download the feed and upsert into stops + routes

Stations go into `stops` and lines into `routes`, both with mode "subway" and agency "NYCT". The
feed lists every platform ("127N", "127S") as well as the station ("127"); only stations are
stored, and each lists the lines that stop there. That matches the ids in the live feeds
(see mta_realtime.station_id) and the demo data in seed.py, so those stops are updated in place.
Safe to run again: it upserts, and removes stations that are no longer in the feed.
Built on the LIRR importer, which has the shared file-reading and line-drawing helpers.
"""
import zipfile
from collections import defaultdict

from . import mta_lirr, queries

FEED_URL = "https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip"
SOURCE_KEY = "mta_subway_gtfs"
SOURCE_INFO = {"name": "MTA subway GTFS (stations and lines)", "stale_after_seconds": 7 * 24 * 3600}
AGENCY = "NYCT"


def _route_order(route_id):
    """Numbered lines first (1-7), then letters: 1 2 3 4 5 6 7 A B C ..."""
    return (0, int(route_id), "") if route_id.isdigit() else (1, 0, route_id)


def parse_feed(zf: zipfile.ZipFile):
    """Turn a subway GTFS zip into (stops, routes) documents ready for MongoDB."""
    rows = mta_lirr._rows
    station_of = {}                                   # platform id -> station id
    station_rows = {}
    for s in rows(zf, "stops.txt"):
        parent = s.get("parent_station") or ""
        station_of[s["stop_id"]] = parent or s["stop_id"]
        if not parent:
            station_rows[s["stop_id"]] = s

    trip_route, trip_shape = {}, {}
    for t in rows(zf, "trips.txt"):
        trip_route[t["trip_id"]] = t["route_id"]
        trip_shape[t["trip_id"]] = t.get("shape_id") or None

    routes_at_station = defaultdict(set)
    stations_on_shape = defaultdict(set)
    for st in rows(zf, "stop_times.txt"):
        trip = st["trip_id"]
        if trip not in trip_route or st["stop_id"] not in station_of:
            continue
        station = station_of[st["stop_id"]]
        routes_at_station[station].add(trip_route[trip])
        if trip_shape[trip]:
            stations_on_shape[trip_shape[trip]].add(station)

    shape_points = defaultdict(list)
    for p in rows(zf, "shapes.txt"):
        shape_points[p["shape_id"]].append((int(p["shape_pt_sequence"]), float(p["shape_pt_lon"]), float(p["shape_pt_lat"])))
    shapes_of_route = defaultdict(set)
    for trip, shape in trip_shape.items():
        if shape in shape_points:
            shapes_of_route[trip_route[trip]].add(shape)

    stops = []
    for sid, s in station_rows.items():
        if sid not in routes_at_station:
            continue                                  # not served by any trip
        stops.append({
            "stop_id": sid, "name": s["stop_name"], "mode": "subway", "agency": AGENCY,
            "location": {"type": "Point", "coordinates": [float(s["stop_lon"]), float(s["stop_lat"])]},
            "route_ids": sorted(routes_at_station[sid], key=_route_order),
            "wheelchair_accessible": s.get("wheelchair_boarding") == "1",
        })
    stops.sort(key=lambda d: d["name"])

    routes = []
    for r in rows(zf, "routes.txt"):
        doc = {
            "route_id": r["route_id"], "short_name": r["route_short_name"] or r["route_id"],
            "long_name": r.get("route_long_name", ""), "mode": "subway", "agency": AGENCY,
            "color": "#" + (r.get("route_color") or "4D5357").upper(),
            "text_color": "#" + (r.get("route_text_color") or "FFFFFF").upper(),
        }
        lines = [mta_lirr._simplify([(lon, lat) for _, lon, lat in sorted(shape_points[sid])])
                 for sid in mta_lirr._covering_shapes(shapes_of_route[r["route_id"]], shape_points, stations_on_shape)]
        if lines:
            doc["shape"] = {"type": "MultiLineString", "coordinates": lines}
        routes.append(doc)
    routes.sort(key=lambda d: _route_order(d["route_id"]))
    return stops, routes


def import_subway(db, zf: zipfile.ZipFile):
    """Upsert subway stations and lines, drop stations that left the feed, and record feed health.

    Fields the feed doesn't have (borough, route directions and headsigns from seed.py) are kept.
    """
    try:
        stops, routes = parse_feed(zf)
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


def main() -> None:
    from .db import get_db

    n_stops, n_routes = import_subway(get_db(), mta_lirr.download(FEED_URL))
    print(f"  imported {n_stops} subway stations and {n_routes} lines")


if __name__ == "__main__":
    main()
