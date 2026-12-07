"""Bus importer tests on tiny hand-made GTFS feeds (no network, no real MongoDB)."""
import io
import zipfile

import mongomock
import pytest

from database import mta_bus, mta_lirr
from database import queries as q
from database.schemas import COLLECTIONS
from schema_check import errors

# Manhattan feed: M15 runs 1 -> 2 -> 3. Stop 9 is in stops.txt but no trip stops there.
# Route M99 is in routes.txt but has no trips, so it is skipped.
MANHATTAN = {
    "routes.txt": "route_id,route_short_name,route_long_name,route_color,route_text_color\n"
                  "M15,M15,1st Av / 2nd Av,00AEEF,FFFFFF\n"
                  "M99,M99,Never Runs,,\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,wheelchair_boarding\n"
                 "1,1 Av / E 14 St,40.7317,-73.9816,1\n"
                 "2,1 Av / E 23 St,40.7369,-73.9782,0\n"
                 "3,1 Av / E 34 St,40.7440,-73.9710,1\n"
                 "9,Closed Stop,40.8,-73.9,1\n",
    "trips.txt": "route_id,service_id,trip_id,direction_id,shape_id\n"
                 "M15,S,t1,0,S1\n"
                 "M15,S,t2,0,S2\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                      "t1,08:00:00,08:00:00,1,1\nt1,08:05:00,08:05:00,2,2\nt1,08:10:00,08:10:00,3,3\n"
                      "t2,08:00:00,08:00:00,2,1\nt2,08:05:00,08:05:00,3,2\n",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
                  "S1,40.7317,-73.9816,1\nS1,40.7369,-73.9782,2\nS1,40.7440,-73.9710,3\n"
                  "S2,40.7369,-73.9782,1\nS2,40.7440,-73.9710,2\n",
}

# Bronx feed: B5 runs 3 -> 4. Stop 3 is a borough-border stop that the Manhattan feed has too.
BRONX = {
    "routes.txt": "route_id,route_short_name,route_long_name,route_color,route_text_color\n"
                  "Bx5,Bx5,Border Run,,\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,wheelchair_boarding\n"
                 "3,1 Av / E 34 St,40.7440,-73.9710,1\n"
                 "4,Willis Av / E 138 St,40.8100,-73.9300,1\n",
    "trips.txt": "route_id,service_id,trip_id,direction_id,shape_id\nBx5,S,b1,0,\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                      "b1,09:00:00,09:00:00,3,1\nb1,09:10:00,09:10:00,4,2\n",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n",
}


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return zipfile.ZipFile(buf)


@pytest.fixture()
def db(monkeypatch):
    db = mongomock.MongoClient()["transithub_test"]

    def upsert(coll, key, docs):          # mongomock's bulk_write doesn't support newer PyMongo
        for doc in docs:
            coll.update_one({key: doc[key]}, {"$set": doc}, upsert=True)

    monkeypatch.setattr(mta_lirr, "_upsert", upsert)
    return db


def test_parse_stops_and_routes():
    stops, routes = mta_bus.parse_feed(make_zip(MANHATTAN))
    by_id = {s["stop_id"]: s for s in stops}
    assert sorted(by_id) == ["1", "2", "3"]                                  # unserved stop 9 skipped
    assert by_id["1"]["location"]["coordinates"] == [-73.9816, 40.7317]      # GeoJSON: lon first
    assert by_id["2"]["wheelchair_accessible"] is False
    assert all(s["mode"] == "bus" and s["agency"] == "MTABUS" for s in stops)
    assert [r["route_id"] for r in routes] == ["M15"]                        # M99 has no trips
    assert routes[0]["color"] == "#00AEEF"
    # S2 passes no stop that S1 misses, so one line is drawn
    assert len(routes[0]["shape"]["coordinates"]) == 1


def test_route_without_shape_has_no_shape_field():
    _, routes = mta_bus.parse_feed(make_zip(BRONX))
    assert "shape" not in routes[0] and routes[0]["color"] == "#0039A6"


def test_route_order_is_natural():
    ids = ["B10", "B2", "Bx1", "B1", "M100", "M15"]
    assert sorted(ids, key=mta_bus._route_order) == ["B1", "B2", "B10", "Bx1", "M15", "M100"]


def test_merge_keeps_every_route_of_a_shared_stop():
    stops, routes = mta_bus.merge([mta_bus.parse_feed(make_zip(MANHATTAN)), mta_bus.parse_feed(make_zip(BRONX))])
    by_id = {s["stop_id"]: s for s in stops}
    assert sorted(by_id) == ["1", "2", "3", "4"]
    assert by_id["3"]["route_ids"] == ["Bx5", "M15"]                        # border stop is on both routes
    assert [r["route_id"] for r in routes] == ["Bx5", "M15"]


def test_import_matches_validators_and_records_source(db):
    assert mta_bus.import_bus(db, [make_zip(MANHATTAN), make_zip(BRONX)]) == (4, 2)
    for name in ("stops", "routes", "data_sources"):
        for doc in db[name].find():
            assert errors(doc, COLLECTIONS[name]["validator"]["$jsonSchema"]) == []
    assert q.source_status(db, mta_bus.SOURCE_KEY)["status"] == "ok"


def test_reimport_removes_stops_that_left_but_keeps_other_agencies(db):
    db.stops.insert_one({"stop_id": "127", "name": "Times Sq - 42 St", "mode": "subway", "agency": "NYCT"})
    mta_bus.import_bus(db, [make_zip(MANHATTAN), make_zip(BRONX)])
    mta_bus.import_bus(db, [make_zip(MANHATTAN)])
    assert sorted(s["stop_id"] for s in db.stops.find()) == ["1", "127", "2", "3"]   # Bronx-only stop 4 is gone
    assert [r["route_id"] for r in db.routes.find()] == ["M15"]


def test_failed_feed_changes_nothing(db):
    mta_bus.import_bus(db, [make_zip(MANHATTAN)])
    broken = {k: v for k, v in BRONX.items() if k != "trips.txt"}
    with pytest.raises(KeyError):
        mta_bus.import_bus(db, [make_zip(MANHATTAN), make_zip(broken)])
    assert db.stops.count_documents({}) == 3                               # still the earlier good import
    assert q.source_status(db, mta_bus.SOURCE_KEY)["status"] == "down"
