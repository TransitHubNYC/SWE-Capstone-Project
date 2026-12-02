"""MTA GTFS-Realtime tests on hand-made feeds in protobuf's JSON mapping (no network, no real MongoDB)."""
from datetime import datetime, timezone

import pytest

from database import mta_realtime as rt
from database.schemas import COLLECTIONS
from schema_check import errors

NOW = 1_800_000_000          # a fixed "current time" in epoch seconds


def text(s):
    return {"translation": [{"text": s, "language": "en"}]}


ALERTS = {"entity": [
    {"id": "lmm:alert:1", "alert": {
        "active_period": [{"start": str(NOW - 600)}],
        "informed_entity": [{"agency_id": "MTASBWY", "route_id": "1"}],
        "effect": "SIGNIFICANT_DELAYS", "header_text": text("1 trains are delayed"),
        "description_text": text("Signal problems at 14 St.")}},
    {"id": "lmm:planned_work:7", "alert": {
        "active_period": [{"start": str(NOW + 3600), "end": str(NOW + 7200)}],
        "informed_entity": [{"route_id": "A"}, {"stop_id": "A28N"}, {"stop_id": "A28S"}],
        "effect": "MODIFIED_SERVICE", "header_text": text("A trains skip 34 St")}},
    {"id": "lmm:alert:2", "alert": {
        "informed_entity": [{"stop_id": "127"}], "effect": "ACCESSIBILITY_ISSUE",
        "header_text": text("Elevator at Times Sq is out of service")}},
    {"id": "lmm:alert:3", "alert": {"informed_entity": [{"route_id": "1"}]}},       # no header: skipped
    {"id": "vehicle-only"},                                                          # not an alert: skipped
]}


def stu(stop, t, delay=None):
    ev = {"time": str(t)}
    if delay is not None:
        ev["delay"] = delay
    return {"stop_id": stop, "arrival": ev}


TRIPS = {"entity": [
    {"id": "a", "trip_update": {"trip": {"trip_id": "t1", "route_id": "1"}, "stop_time_update": [
        stu("132S", NOW + 60), stu("128S", NOW + 300, delay=90), stu("127S", NOW + 480, delay=90)]}},
    {"id": "b", "trip_update": {"trip": {"trip_id": "t2", "route_id": "1"}, "stop_time_update": [
        stu("127N", NOW + 120), stu("128N", NOW + 400)]}},
    {"id": "c", "trip_update": {"trip": {"trip_id": "t3", "route_id": "2"}, "stop_time_update": [
        stu("127S", NOW + 30)]}},                                           # other line
    {"id": "d", "trip_update": {"trip": {"trip_id": "t4", "route_id": "1"}, "stop_time_update": [
        stu("127S", NOW - 600)]}},                                          # already left
    {"id": "e", "trip_update": {"trip": {"trip_id": "t5", "route_id": "1"}, "stop_time_update": [
        stu("127S", NOW + 6 * 3600)]}},                                     # too far ahead
    {"id": "f", "vehicle": {}},
]}


def test_station_id():
    assert rt.station_id("127N") == "127" and rt.station_id("A28S") == "A28"
    assert rt.station_id("127") == "127" and rt.station_id("401234") == "401234"
    assert rt.station_id("N") == "N" and rt.station_id("") == ""


def test_parse_alerts_fields():
    docs = {d["alert_id"]: d for d in rt.parse_alerts(ALERTS, at=datetime(2027, 1, 1, tzinfo=timezone.utc))}
    assert sorted(docs) == ["lmm:alert:1", "lmm:alert:2", "lmm:planned_work:7"]

    delay = docs["lmm:alert:1"]
    assert (delay["effect"], delay["severity"], delay["is_planned"]) == ("delay", "warning", False)
    assert delay["route_ids"] == ["1"] and delay["description"] == "Signal problems at 14 St."
    assert delay["active_periods"][0]["start"] == datetime.fromtimestamp(NOW - 600, tz=timezone.utc)
    assert delay["active_periods"][0]["end"] is None

    planned = docs["lmm:planned_work:7"]
    assert planned["is_planned"] is True and planned["effect"] == "planned_work"
    assert planned["stop_ids"] == ["A28"]                                    # N and S platforms collapse
    assert planned["active_periods"][0]["end"] == datetime.fromtimestamp(NOW + 7200, tz=timezone.utc)

    elevator = docs["lmm:alert:2"]
    assert elevator["effect"] == "elevator_outage" and elevator["stop_ids"] == ["127"]
    assert elevator["active_periods"][0]["start"].year == 2027                # no period: starts "now"


def test_alerts_match_database_schema():
    schema = COLLECTIONS["service_alerts"]["validator"]["$jsonSchema"]
    for doc in rt.parse_alerts(ALERTS):
        problems = errors({**doc, "source": "mta_alerts", "updated_at": datetime.now(timezone.utc)}, schema)
        assert problems == [], doc["alert_id"]


def test_parse_arrivals_northbound_and_southbound():
    got = rt.parse_arrivals(TRIPS, "127", NOW)
    assert [(a["trip_id"], a["minutes"], a["direction_id"]) for a in got] == [("t3", 0, 1), ("t2", 2, 0), ("t1", 8, 1)]
    assert got[0]["route_id"] == "2"
    assert next(a for a in got if a["trip_id"] == "t1")["last_stop_id"] == "127"
    assert next(a for a in got if a["trip_id"] == "t1")["delay_seconds"] == 90


def test_parse_arrivals_filters():
    assert [a["trip_id"] for a in rt.parse_arrivals(TRIPS, "127", NOW, route_ids={"1"})] == ["t2", "t1"]
    assert rt.parse_arrivals(TRIPS, "999", NOW) == []
    assert rt.parse_arrivals({}, "127", NOW) == []


def test_cached_feed_reuses_download():
    calls = []
    rt._cache.clear()
    fetch = lambda path: calls.append(path) or {"entity": []}
    rt.cached_feed("x", fetch)
    rt.cached_feed("x", fetch)
    assert calls == ["x"]
    rt.cached_feed("x", fetch, ttl=0)
    assert calls == ["x", "x"]


# ------------------------------------------------------------------ tests that need the in-memory database

@pytest.fixture()
def db():
    mongomock = pytest.importorskip("mongomock")
    db = mongomock.MongoClient()["transithub_test"]
    db.stops.insert_many([
        {"stop_id": "127", "name": "Times Sq - 42 St", "mode": "subway", "route_ids": ["1", "2"]},
        {"stop_id": "128", "name": "34 St - Penn Station", "mode": "subway", "route_ids": ["1"]},
    ])
    db.routes.insert_one({"route_id": "1", "short_name": "1", "mode": "subway", "directions": [
        {"direction_id": 0, "headsign": "Uptown", "stop_ids": []}, {"direction_id": 1, "headsign": "Downtown", "stop_ids": []}]})
    rt._cache.clear()
    return db


def test_import_alerts_replaces_old_and_records_health(db):
    db.service_alerts.insert_one({"alert_id": "gone", "source": "mta_alerts"})
    db.service_alerts.insert_one({"alert_id": "admin-made", "source": "admin"})
    assert rt.import_alerts(db, feeds=["f"], fetch=lambda p: ALERTS) == 3
    ids = {a["alert_id"] for a in db.service_alerts.find()}
    assert ids == {"lmm:alert:1", "lmm:alert:2", "lmm:planned_work:7", "admin-made"}    # stale MTA alert removed
    assert db.data_sources.find_one({"key": "mta_alerts"})["status"] == "ok"
    rt.import_alerts(db, feeds=["f"], fetch=lambda p: ALERTS)                            # idempotent
    assert db.service_alerts.count_documents({"alert_id": "lmm:alert:1"}) == 1


def test_failed_import_keeps_existing_alerts(db):
    rt.import_alerts(db, feeds=["f"], fetch=lambda p: ALERTS)

    def boom(path):
        raise rt.FeedError("down")

    with pytest.raises(rt.FeedError):
        rt.import_alerts(db, feeds=["f"], fetch=boom)
    assert db.service_alerts.count_documents({}) == 3
    assert db.data_sources.find_one({"key": "mta_alerts"})["status"] == "down"


def test_arrivals_for_stop(db):
    out = rt.arrivals_for_stop(db, "127", fetch=lambda p: TRIPS, now_epoch=NOW)
    assert out["live"] is True and out["name"] == "Times Sq - 42 St"
    assert [a["trip_id"] for a in out["arrivals"]] == ["t3", "t2", "t1"]    # soonest first; both lines at the stop
    northbound = out["arrivals"][1]
    assert northbound["minutes"] == 2 and northbound["destination"] == "34 St - Penn Station"   # trip ends at 128
    southbound = next(a for a in out["arrivals"] if a["trip_id"] == "t1")
    assert southbound["destination"] == "Times Sq - 42 St"
    assert southbound["scheduled_at"] < southbound["arrival_at"]       # 90 s late


def test_arrivals_when_mta_is_down(db):
    def boom(path):
        raise rt.FeedError("timeout")

    out = rt.arrivals_for_stop(db, "127", fetch=boom, now_epoch=NOW)
    assert out["live"] is False and out["arrivals"] == [] and "timeout" in out["error"]
    assert db.data_sources.find_one({"key": "mta_arrivals"})["status"] == "down"


def test_arrivals_unknown_stop(db):
    assert rt.arrivals_for_stop(db, "nope", fetch=lambda p: TRIPS) is None
