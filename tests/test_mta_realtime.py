"""MTA GTFS-Realtime alert tests on hand-made feeds in protobuf's JSON mapping (no network, no real MongoDB)."""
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


# ------------------------------------------------------------------ tests that need the in-memory database

@pytest.fixture()
def db():
    mongomock = pytest.importorskip("mongomock")
    db = mongomock.MongoClient()["transithub_test"]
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
