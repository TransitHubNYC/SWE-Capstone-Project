"""Citi Bike GBFS importer tests on hand-made feeds (no network, no real MongoDB)."""
from datetime import datetime, timezone

import pytest

from database import citibike_gbfs as gbfs
from database.schemas import COLLECTIONS
from schema_check import errors

INFO = [
    {"station_id": "a1", "name": "W 42 St & 8 Ave", "lat": 40.7575, "lon": -73.9899, "capacity": 47},
    {"station_id": "a2", "name": "Broadway & W 36 St", "lat": 40.7509, "lon": -73.9880, "capacity": 39},
    {"station_id": "a3", "name": "Closed Station", "lat": 40.7400, "lon": -73.9900, "capacity": 20},
    {"station_id": "a4", "name": "No Status Station", "lat": 40.7300, "lon": -73.9800, "capacity": 15},
    {"station_id": "bad", "name": "No Location"},                                  # skipped
    {"name": "No Id", "lat": 40.7, "lon": -73.9},                                  # skipped
]
STATUS = [
    {"station_id": "a1", "num_bikes_available": 12, "num_ebikes_available": 3, "num_docks_available": 32,
     "is_installed": 1, "is_renting": 1, "is_returning": 1, "last_reported": 1_800_000_000},
    {"station_id": "a2", "num_bikes_available": 0, "num_ebikes_available": 0, "num_docks_available": 39,
     "is_installed": 1, "is_renting": 1, "is_returning": 1},
    {"station_id": "a3", "num_bikes_available": 5, "num_ebikes_available": 1, "num_docks_available": -2,
     "is_installed": 0, "is_renting": 0, "is_returning": 0},
]


def fake_fetch(name):
    return {"station_information": INFO, "station_status": STATUS}[name]


def test_parse_joins_the_two_feeds():
    docs = {d["station_id"]: d for d in gbfs.parse_stations(INFO, STATUS)}
    assert set(docs) == {"a1", "a2", "a3", "a4"}                       # the two broken entries are skipped
    a1 = docs["a1"]
    assert a1["location"] == {"type": "Point", "coordinates": [-73.9899, 40.7575]}     # [lon, lat]
    assert (a1["bikes_available"], a1["ebikes_available"], a1["docks_available"]) == (12, 3, 32)
    assert a1["status"] == "active" and a1["is_renting"] is True
    assert a1["last_reported"] == datetime.fromtimestamp(1_800_000_000, tz=timezone.utc)


def test_station_states():
    docs = {d["station_id"]: d for d in gbfs.parse_stations(INFO, STATUS)}
    assert docs["a2"]["status"] == "active" and docs["a2"]["bikes_available"] == 0
    assert docs["a3"]["status"] == "out_of_service"
    assert docs["a3"]["docks_available"] == 0                          # negative counts are clamped
    assert docs["a4"]["status"] == "offline"                           # no status entry: never shown as available
    assert docs["a4"]["is_renting"] is False


def test_documents_match_database_schema():
    schema = COLLECTIONS["bike_stations"]["validator"]["$jsonSchema"]
    for doc in gbfs.parse_stations(INFO, STATUS):
        assert errors(doc, schema) == [], doc["station_id"]


@pytest.fixture
def db(monkeypatch):
    mongomock = pytest.importorskip("mongomock")

    def upsert_many(coll, docs):          # mongomock's bulk_write doesn't support newer PyMongo
        for d in docs:
            coll.update_one({"station_id": d["station_id"]}, {"$set": d}, upsert=True)

    monkeypatch.setattr(gbfs, "_upsert_many", upsert_many)
    return mongomock.MongoClient()["transithub_test"]


def test_import_stores_stations_and_records_health(db):
    assert gbfs.import_stations(db, fetch=fake_fetch) == 4
    assert db.bike_stations.count_documents({}) == 4
    source = db.data_sources.find_one({"key": "citibike_gbfs"})
    assert source["status"] == "ok" and source["stale_after_seconds"] == 120
    gbfs.import_stations(db, fetch=fake_fetch)                          # idempotent
    assert db.bike_stations.count_documents({}) == 4


def test_import_removes_sample_and_departed_stations_only(db):
    db.bike_stations.insert_many([
        {"station_id": "sample-42-8av", "name": "fake"},
        {"station_id": "old", "name": "closed for good", "source": "citibike_gbfs"},
        {"station_id": "other", "name": "another provider", "source": "someone_else"},
    ])
    gbfs.import_stations(db, fetch=fake_fetch)
    ids = {s["station_id"] for s in db.bike_stations.find()}
    assert "sample-42-8av" not in ids and "old" not in ids
    assert "other" in ids and "a1" in ids


def test_a_failed_download_changes_nothing_and_is_recorded(db):
    db.bike_stations.insert_one({"station_id": "sample-keep", "name": "keep me"})

    def broken(name):
        raise gbfs.FeedError("network down")

    with pytest.raises(gbfs.FeedError):
        gbfs.import_stations(db, fetch=broken)
    assert db.bike_stations.count_documents({}) == 1                   # nothing deleted
    source = db.data_sources.find_one({"key": "citibike_gbfs"})
    assert source["status"] == "down" and "network down" in source["last_error"]


def test_an_empty_feed_does_not_wipe_the_stations(db):
    db.bike_stations.insert_one({"station_id": "a1", "name": "keep me", "source": "citibike_gbfs"})
    with pytest.raises(gbfs.FeedError):
        gbfs.import_stations(db, fetch=lambda name: [])
    assert db.bike_stations.count_documents({}) == 1