"""Subway importer tests on a tiny hand-made GTFS feed (no network, no real MongoDB)."""
import io
import zipfile

import pytest

from database import mta_lirr, mta_subway
from database.schemas import COLLECTIONS
from schema_check import errors

# Station 127 has two platforms and is served by the 1 and 2; station A27 by the A only.
# Station 999 is in stops.txt but no trip stops there.
FEED = {
    "routes.txt": "route_id,route_short_name,route_long_name,route_type,route_color,route_text_color\n"
                  "1,1,Broadway - 7 Avenue Local,1,D82233,FFFFFF\n"
                  "2,2,7 Avenue Express,1,D82233,FFFFFF\n"
                  "A,A,8 Avenue Express,1,0062CF,FFFFFF\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station,wheelchair_boarding\n"
                 "127,Times Sq - 42 St,40.75529,-73.98714,1,,1\n"
                 "127N,Times Sq - 42 St,40.75529,-73.98714,,127,\n"
                 "127S,Times Sq - 42 St,40.75529,-73.98714,,127,\n"
                 "A27,42 St - Port Authority Bus Terminal,40.75731,-73.98973,1,,2\n"
                 "A27N,42 St - Port Authority Bus Terminal,40.75731,-73.98973,,A27,\n"
                 "999,Closed Station,40.8,-73.9,1,,1\n",
    "trips.txt": "route_id,trip_id,shape_id\n1,t1,S1\n2,t2,S2\nA,t3,SA\n",
    "stop_times.txt": "trip_id,stop_id,stop_sequence\n"
                      "t1,127N,1\nt1,127S,2\nt2,127N,1\nt3,A27N,1\n",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
                  "S1,40.75529,-73.98714,2\nS1,40.7500,-73.9900,1\n"
                  "S2,40.75529,-73.98714,1\nS2,40.7600,-73.9800,2\n"
                  "SA,40.75731,-73.98973,1\nSA,40.7650,-73.9850,2\n",
}


def make_zip(files=FEED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return zipfile.ZipFile(buf)


def test_parse_stations():
    stops, _ = mta_subway.parse_feed(make_zip())
    by_id = {s["stop_id"]: s for s in stops}
    assert sorted(by_id) == ["127", "A27"]                                   # platforms and unserved 999 skipped
    assert by_id["127"]["route_ids"] == ["1", "2"]                           # lines from both platforms combined
    assert by_id["127"]["location"]["coordinates"] == [-73.98714, 40.75529]  # GeoJSON: lon first
    assert by_id["127"]["wheelchair_accessible"] is True
    assert by_id["A27"]["wheelchair_accessible"] is False                    # GTFS 2 = not accessible
    assert all(s["mode"] == "subway" and s["agency"] == "NYCT" for s in stops)


def test_parse_lines():
    _, routes = mta_subway.parse_feed(make_zip())
    assert [r["route_id"] for r in routes] == ["1", "2", "A"]               # numbers before letters
    one = routes[0]
    assert one["short_name"] == "1" and one["color"] == "#D82233" and one["mode"] == "subway"
    assert one["shape"]["type"] == "MultiLineString"
    assert one["shape"]["coordinates"][0][0] == [-73.99, 40.75]              # shape points sorted by sequence


def test_route_order():
    assert sorted(["A", "10", "2", "1", "GS", "7"], key=mta_subway._route_order) == ["1", "2", "7", "10", "A", "GS"]


def test_documents_match_database_schema():
    stops, routes = mta_subway.parse_feed(make_zip())
    extra = {"source": "mta_subway_gtfs", "updated_at": __import__("datetime").datetime.now()}
    for doc in stops:
        assert errors({**doc, **extra}, COLLECTIONS["stops"]["validator"]["$jsonSchema"]) == []
    for doc in routes:
        assert errors({**doc, **extra}, COLLECTIONS["routes"]["validator"]["$jsonSchema"]) == []


# ------------------------------------------------------------------ tests that need the in-memory database

@pytest.fixture()
def db(monkeypatch):
    mongomock = pytest.importorskip("mongomock")
    db = mongomock.MongoClient()["transithub_test"]

    def upsert(coll, key, docs):          # mongomock's bulk_write doesn't support newer PyMongo
        for doc in docs:
            coll.update_one({key: doc[key]}, {"$set": doc}, upsert=True)

    monkeypatch.setattr(mta_lirr, "_upsert", upsert)
    return db


def test_import_updates_demo_data_and_removes_closed_stations(db):
    db.stops.insert_one({"stop_id": "127", "name": "Old name", "mode": "subway", "borough": "Manhattan"})
    db.stops.insert_one({"stop_id": "gone", "name": "Closed", "mode": "subway", "agency": "NYCT"})
    db.stops.insert_one({"stop_id": "lirr-1", "name": "Penn", "mode": "rail", "agency": "LIRR"})
    db.routes.insert_one({"route_id": "1", "short_name": "1", "mode": "subway",
                          "directions": [{"direction_id": 0, "headsign": "Uptown", "stop_ids": []}]})

    assert mta_subway.import_subway(db, make_zip()) == (2, 3)

    assert db.stops.find_one({"stop_id": "127"})["name"] == "Times Sq - 42 St"
    assert db.stops.find_one({"stop_id": "127"})["borough"] == "Manhattan"          # demo-only field kept
    assert db.stops.find_one({"stop_id": "gone"}) is None
    assert db.stops.find_one({"stop_id": "lirr-1"}) is not None                     # other agencies untouched
    assert db.routes.find_one({"route_id": "1"})["directions"][0]["headsign"] == "Uptown"
    assert db.data_sources.find_one({"key": "mta_subway_gtfs"})["status"] == "ok"


def test_bad_feed_changes_nothing_and_records_failure(db):
    db.stops.insert_one({"stop_id": "127", "name": "Keep me", "mode": "subway", "agency": "NYCT"})
    with pytest.raises(KeyError):
        mta_subway.import_subway(db, make_zip({"routes.txt": "route_id\n1\n"}))
    assert db.stops.find_one({"stop_id": "127"})["name"] == "Keep me"
    assert db.data_sources.find_one({"key": "mta_subway_gtfs"})["status"] == "down"
