"""OpenStreetMap places importer tests on hand-made Overpass results (no network, no real MongoDB)."""
import pytest

from database import osm_places as osm
from database.schemas import COLLECTIONS
from schema_check import errors

ELEMENTS = [
    {"type": "node", "id": 1, "lat": 40.7560, "lon": -73.9865,
     "tags": {"tourism": "hotel", "name": "Test Midtown Hotel", "addr:housenumber": "100", "addr:street": "W 43rd St",
              "addr:city": "New York", "phone": "+1 212 555 0101", "website": "https://example.com"}},
    {"type": "way", "id": 2, "center": {"lat": 40.7308, "lon": -73.9974},
     "tags": {"leisure": "park", "name": "Test Square Park", "opening_hours": "06:00-24:00"}},
    {"type": "node", "id": 3, "lat": 40.7510, "lon": -73.9905,
     "tags": {"amenity": "fast_food", "name": "Test Pizza", "opening_hours": "Mo-Th 11:00-23:00; Fr-Sa 11:00-02:00; Su off",
              "addr:suburb": "Midtown"}},
    {"type": "node", "id": 4, "lat": 40.7450, "lon": -73.9970, "tags": {"tourism": "guest_house", "name": "Test B&B"}},
    {"type": "node", "id": 5, "lat": 40.7400, "lon": -73.9900, "tags": {"amenity": "restaurant"}},            # no name
    {"type": "node", "id": 6, "lat": 40.7410, "lon": -73.9910, "tags": {"amenity": "atm", "operator": "Chase"}},
    {"type": "node", "id": 7, "lat": 40.7420, "lon": -73.9920, "tags": {"amenity": "atm"}},                   # no name at all
    {"type": "node", "id": 8, "tags": {"amenity": "cafe", "name": "Nowhere Cafe"}},                           # no location
    {"type": "node", "id": 9, "lat": 40.7, "lon": -73.9, "tags": {"amenity": "bench", "name": "A Bench"}},   # not shown
]
ELEMENTS.append(dict(ELEMENTS[0]))                                                              # the same hotel returned twice


def fake_fetch(group):
    return ELEMENTS if group == "lodging" else []


def test_parse_maps_categories_and_places():
    docs = {d["external_id"]: d for d in osm.parse_elements(ELEMENTS)}
    assert set(docs) == {"node/1", "way/2", "node/3", "node/4", "node/6"}      # unusable ones skipped, duplicate merged
    hotel = docs["node/1"]
    assert hotel["category"] == "hotel" and hotel["is_lodging"] is True and hotel["source"] == "osm"
    assert hotel["location"] == {"type": "Point", "coordinates": [-73.9865, 40.7560]}          # [lon, lat]
    assert hotel["address"] == "100 W 43rd St, New York"
    assert docs["way/2"]["location"]["coordinates"] == [-73.9974, 40.7308]                     # centre of the area
    assert docs["node/3"]["category"] == "restaurant" and docs["node/3"]["neighborhood"] == "Midtown"
    assert docs["node/4"]["category"] == "bnb" and docs["node/4"]["is_lodging"] is True
    assert docs["node/6"]["name"] == "Chase ATM" and docs["node/6"]["is_lodging"] is False


def test_documents_match_database_schema():
    schema = COLLECTIONS["businesses"]["validator"]["$jsonSchema"]
    for doc in osm.parse_elements(ELEMENTS):
        assert errors(doc, schema) == [], doc["external_id"]


def test_opening_hours():
    assert osm.parse_hours("24/7") == [{"day": d, "open": "00:00", "close": "23:59"} for d in range(7)]
    assert osm.parse_hours("Mo-Fr 09:00-17:00") == [{"day": d, "open": "09:00", "close": "17:00"} for d in range(5)]
    assert osm.parse_hours("9:00-17:30")[0] == {"day": 0, "open": "09:00", "close": "17:30"}      # every day
    assert osm.parse_hours("06:00-24:00")[0]["close"] == "23:59"
    split = osm.parse_hours("Mo 11:00-15:00,17:00-23:00")
    assert [(h["open"], h["close"]) for h in split] == [("11:00", "15:00"), ("17:00", "23:00")]
    late = osm.parse_hours("Mo-Th 11:00-23:00; Fr-Sa 11:00-02:00; Su off")
    assert {h["day"] for h in late} == {0, 1, 2, 3, 4, 5}                                        # Sunday closed
    assert [h for h in late if h["day"] == 4] == [{"day": 4, "open": "11:00", "close": "02:00"}]  # past midnight
    assert osm.parse_hours("Mo-Su 08:00-20:00; We off") and 2 not in {h["day"] for h in osm.parse_hours("Mo-Su 08:00-20:00; We off")}
    assert [h["day"] for h in osm.parse_hours("Sa-Mo 10:00-12:00")] == [0, 5, 6]                  # wraps the weekend


@pytest.mark.parametrize("text", [None, "", "by appointment", "Mo-Fr sunrise-sunset", "Mo-Fr 09:00-17:00; PH off",
                                  "Jan-Mar Mo 09:00-17:00", "Mo-Fr 25:00-26:00", "Mo 09:00-09:00"])
def test_unreadable_hours_give_nothing_instead_of_a_guess(text):
    assert osm.parse_hours(text) == []


@pytest.fixture
def db(monkeypatch):
    mongomock = pytest.importorskip("mongomock")

    def upsert_many(coll, docs):          # mongomock's bulk_write doesn't support newer PyMongo
        for d in docs:
            coll.update_one({"source": d["source"], "external_id": d["external_id"]}, {"$set": d}, upsert=True)

    monkeypatch.setattr(osm, "_upsert_many", upsert_many)
    return mongomock.MongoClient()["transithub_test"]


def test_import_stores_places_and_records_health(db):
    assert osm.import_places(db, fetch=fake_fetch, log=lambda *_: None) == 5
    assert db.businesses.count_documents({"source": "osm"}) == 5
    source = db.data_sources.find_one({"key": "osm_places"})
    assert source["status"] == "ok"
    osm.import_places(db, fetch=fake_fetch, log=lambda *_: None)                # idempotent
    assert db.businesses.count_documents({"source": "osm"}) == 5


def test_import_removes_sample_and_closed_places_only(db):
    db.businesses.insert_many([
        {"name": "fake", "source": "manual", "external_id": "sample-hotel-1", "category": "hotel"},
        {"name": "closed", "source": "osm", "external_id": "node/999", "category": "cafe", "updated_at": osm.queries.now().replace(year=2020)},
        {"name": "ours", "source": "manual", "external_id": "our-own-1", "category": "cafe"},
    ])
    osm.import_places(db, fetch=fake_fetch, log=lambda *_: None)
    ids = {b["external_id"] for b in db.businesses.find()}
    assert "sample-hotel-1" not in ids and "node/999" not in ids
    assert "our-own-1" in ids and "node/1" in ids


def test_a_failed_download_changes_nothing_and_is_recorded(db):
    db.businesses.insert_one({"name": "keep me", "source": "manual", "external_id": "sample-keep", "category": "cafe"})

    def broken(group):
        raise osm.FeedError("network down")

    with pytest.raises(osm.FeedError):
        osm.import_places(db, fetch=broken, log=lambda *_: None)
    assert db.businesses.count_documents({}) == 1
    source = db.data_sources.find_one({"key": "osm_places"})
    assert source["status"] == "down" and "network down" in source["last_error"]


def test_an_empty_result_does_not_wipe_the_places(db):
    db.businesses.insert_one({"name": "keep me", "source": "osm", "external_id": "node/5", "category": "cafe",
                              "updated_at": osm.queries.now()})
    with pytest.raises(osm.FeedError):
        osm.import_places(db, fetch=lambda group: [], log=lambda *_: None)
    assert db.businesses.count_documents({}) == 1


def test_overpass_query_covers_the_five_boroughs():
    q = osm.overpass_query("lodging")
    assert q.startswith("[out:json]") and "40.49,-74.27,40.92,-73.68" in q and "out center tags" in q
    assert all(osm.overpass_query(g) for g in osm.GROUPS)
