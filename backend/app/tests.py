from unittest.mock import patch

import mongomock
from rest_framework.test import APISimpleTestCase

from database import seed as seed_module
from database.schemas import COLLECTIONS

DEMO = "demo@transithub.test"
ADMIN = "admin@transithub.test"
PASSWORD = "password123"
NEW_USER = {"name": "Test Rider", "email": "rider@example.com",
            "password": "transit12345", "confirm": "transit12345"}


def make_db():
    """A fresh in-memory database with the real collections, indexes and sample data."""
    db = mongomock.MongoClient()["transithub_api_test"]
    for name, spec in COLLECTIONS.items():
        db.create_collection(name)
        for ix in spec["indexes"]:
            d = ix.document
            if "partialFilterExpression" in d or "sparse" in d:
                continue
            db[name].create_index(list(d["key"].items()), unique=d.get("unique", False))

    def upsert(coll, key, docs):          # mongomock's bulk_write doesn't support newer PyMongo
        for doc in docs:
            coll.update_one({key: doc[key]}, {"$set": doc}, upsert=True)

    with patch.object(seed_module, "_upsert", upsert):
        seed_module.seed(db)
    return db


class ApiTestCase(APISimpleTestCase):
    """Points every API module at the in-memory database."""

    def setUp(self):
        self.db = make_db()
        for target in ("backend.app.api.get_db", "backend.app.api_more.get_db", "backend.app.api_info.get_db",
                       "backend.app.authentication.get_db"):
            patcher = patch(target, return_value=self.db)
            patcher.start()
            self.addCleanup(patcher.stop)

    def login(self, email=DEMO, password=PASSWORD):
        """Log in through the API and send the token with every later request."""
        res = self.client.post("/api/login/", {"email": email, "password": password}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer " + res.json()["token"])
        return res.json()

    def signup(self, **overrides):
        return self.client.post("/api/signup/", {**NEW_USER, **overrides}, format="json")


class HealthTests(ApiTestCase):
    def test_ok_when_mongodb_reachable(self):
        with patch("backend.app.api.ping", return_value=True):
            res = self.client.get("/api/health/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"status": "ok", "mongodb": "ok"})

    def test_503_when_mongodb_down(self):
        with patch("backend.app.api.ping", side_effect=Exception("no server")):
            res = self.client.get("/api/health/")
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json()["mongodb"], "unreachable")


class SignupTests(ApiTestCase):
    def test_creates_verified_user_with_hashed_password(self):
        res = self.signup()
        self.assertEqual(res.status_code, 201, res.content)
        user = self.db.users.find_one({"email": "rider@example.com"})
        self.assertIsNotNone(user)
        self.assertTrue(user["email_verified"])
        self.assertNotEqual(user["password_hash"], NEW_USER["password"])
        self.assertEqual(user["display_name"], "Test Rider")

    def test_new_user_can_log_in_straight_away(self):
        self.signup()
        data = self.login("rider@example.com", NEW_USER["password"])
        self.assertEqual(data["user"]["display_name"], "Test Rider")

    def test_rejects_mismatched_passwords(self):
        res = self.signup(confirm="something-else1")
        self.assertEqual(res.status_code, 400)
        self.assertIn("do not match", res.json()["error"])
        self.assertIsNone(self.db.users.find_one({"email": "rider@example.com"}))

    def test_rejects_weak_password(self):
        res = self.signup(password="short1", confirm="short1")
        self.assertEqual(res.status_code, 400)
        self.assertIn("10 characters", res.json()["error"])

    def test_rejects_missing_name(self):
        res = self.signup(name="  ")
        self.assertEqual(res.status_code, 400)

    def test_rejects_invalid_email(self):
        res = self.signup(email="not-an-email")
        self.assertEqual(res.status_code, 400)

    def test_rejects_duplicate_email(self):
        self.assertEqual(self.signup().status_code, 201)
        res = self.signup()
        self.assertEqual(res.status_code, 400)
        self.assertIn("already exists", res.json()["error"])


class LoginTests(ApiTestCase):
    def test_login_returns_token_and_user(self):
        data = self.login()
        self.assertTrue(data["token"])
        self.assertEqual(data["user"]["email"], DEMO)
        self.assertEqual(data["user"]["role"], "user")

    def test_admin_role_is_returned(self):
        self.assertEqual(self.login(ADMIN)["user"]["role"], "admin")

    def test_wrong_password_is_rejected(self):
        res = self.client.post("/api/login/", {"email": DEMO, "password": "wrong-password1"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("incorrect", res.json()["error"])

    def test_unknown_email_gets_the_same_message(self):
        res = self.client.post("/api/login/", {"email": "nobody@example.com", "password": "x"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("incorrect", res.json()["error"])

    def test_me_requires_a_token(self):
        self.assertEqual(self.client.get("/api/me/").status_code, 401)

    def test_me_with_a_valid_token(self):
        self.login()
        res = self.client.get("/api/me/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["email"], DEMO)

    def test_a_made_up_token_is_rejected(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        self.assertEqual(self.client.get("/api/me/").status_code, 401)

    def test_logout_ends_the_session(self):
        self.login()
        self.assertEqual(self.client.post("/api/logout/").status_code, 200)
        self.assertEqual(self.client.get("/api/me/").status_code, 401)

    def test_account_locks_after_five_failed_attempts(self):
        for _ in range(5):
            self.client.post("/api/login/", {"email": DEMO, "password": "wrong-password1"}, format="json")
        res = self.client.post("/api/login/", {"email": DEMO, "password": PASSWORD}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Too many failed attempts", res.json()["error"])


class StopsFaresAlertsTests(ApiTestCase):
    def test_fares_lists_the_four_standard_tickets(self):
        res = self.client.get("/api/fares/")
        self.assertEqual(res.status_code, 200)
        codes = [f["code"] for f in res.json()]
        self.assertEqual(sorted(codes), ["bus", "citibike_day", "lirr", "single"])
        single = next(f for f in res.json() if f["code"] == "single")
        self.assertEqual(single["price_usd"], 3.0)

    def test_nearby_stops_response_shape(self):
        fake = [{"stop_id": "127", "name": "Times Sq - 42 St", "mode": "subway", "route_ids": ["1"],
                 "walk_minutes": 1, "distance_m": 12.4, "location": {"type": "Point"}}]
        with patch("backend.app.api.queries.nearby_stops", return_value=fake) as nearby:
            res = self.client.get("/api/stops/nearby/?lat=40.7553&lon=-73.9871")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), [{"stop_id": "127", "name": "Times Sq - 42 St", "mode": "subway",
                                       "route_ids": ["1"], "walk_minutes": 1, "distance_m": 12}])
        self.assertEqual(nearby.call_args.args[1:3], (40.7553, -73.9871))

    def test_nearby_stops_defaults_to_times_square(self):
        with patch("backend.app.api.queries.nearby_stops", return_value=[]) as nearby:
            self.client.get("/api/stops/nearby/")
        self.assertEqual(nearby.call_args.args[1:3], (40.7553, -73.9871))

    def test_nearby_stops_rejects_bad_coordinates(self):
        res = self.client.get("/api/stops/nearby/?lat=abc&lon=1")
        self.assertEqual(res.status_code, 400)

    def test_map_returns_lirr_stations_and_branches(self):
        self.db.stops.insert_one({"stop_id": "lirr-237", "name": "Penn Station", "mode": "rail", "agency": "LIRR",
                                  "location": {"type": "Point", "coordinates": [-73.9935, 40.7506]},
                                  "route_ids": ["lirr-1"], "wheelchair_accessible": True})
        self.db.routes.insert_one({"route_id": "lirr-1", "short_name": "Babylon", "long_name": "Babylon Branch",
                                   "mode": "rail", "agency": "LIRR", "color": "#00985F", "text_color": "#FFFFFF",
                                   "shape": {"type": "MultiLineString", "coordinates": [[[-73.99, 40.75], [-73.32, 40.70]]]}})
        res = self.client.get("/api/map/?agency=LIRR")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {
            "stops": [{"stop_id": "lirr-237", "name": "Penn Station", "lon": -73.9935, "lat": 40.7506,
                       "route_ids": ["lirr-1"], "accessible": True}],
            "routes": [{"route_id": "lirr-1", "name": "Babylon Branch", "color": "#00985F", "text_color": "#FFFFFF",
                        "lines": [[[-73.99, 40.75], [-73.32, 40.70]]]}],
        })

    def test_map_leaves_out_other_agencies(self):
        res = self.client.get("/api/map/")          # sample data has subway and bus stops only
        self.assertEqual(res.json(), {"stops": [], "routes": []})

    def test_map_can_return_every_mode(self):
        res = self.client.get("/api/map/?agency=all")
        self.assertEqual(res.status_code, 200)
        lines = {r["route_id"]: r["lines"] for r in res.json()["routes"]}
        self.assertTrue({"1", "A", "M15"} <= set(lines))
        self.assertTrue(lines["1"])          # drawn through its ordered stops

    def test_map_all_leaves_out_the_bus_network(self):
        self.db.stops.insert_one({"stop_id": "401001", "name": "Real Bus Stop", "mode": "bus", "agency": "MTABUS",
                                  "location": {"type": "Point", "coordinates": [-73.98, 40.73]},
                                  "route_ids": ["M15"], "wheelchair_accessible": True})
        everything = self.client.get("/api/map/?agency=all").json()
        self.assertNotIn("401001", [s["stop_id"] for s in everything["stops"]])
        buses = self.client.get("/api/map/?agency=MTABUS").json()          # still available by name
        self.assertEqual([s["stop_id"] for s in buses["stops"]], ["401001"])
    
    def test_my_routes_require_login(self):
        self.assertEqual(self.client.get("/api/my-routes/").status_code, 401)
        self.assertEqual(self.client.post("/api/my-routes/", {"route_id": "1"}, format="json").status_code, 401)
        self.assertEqual(self.client.delete("/api/my-routes/1/").status_code, 401)

    def test_my_map_saves_route_and_returns_map_data_and_alerts(self):
        self.login()
        res = self.client.post("/api/my-routes/", {"route_id": "a"}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        self.assertEqual([route["route_id"] for route in data["routes"]], ["A"])
        route = data["routes"][0]
        self.assertEqual(route["name"], "8 Avenue Express")
        self.assertEqual(route["stop_count"], 3)
        self.assertEqual(route["directions"], ["Uptown", "Downtown"])
        self.assertEqual(len(route["lines"]), 2)  # route geometry falls back to its ordered MTA stops
        self.assertEqual(sorted(stop["stop_id"] for stop in data["stops"]), ["A27", "A28", "A32"])
        self.assertIn("Elevator out of service at 34 St - Penn Station",
                      [alert["header"] for alert in data["alerts"]])
        self.assertIn("A", [item["route_id"] for item in data["available_routes"]])
        self.assertNotIn("M15", [item["route_id"] for item in data["available_routes"]])

    def test_my_map_rejects_unknown_and_non_subway_routes(self):
        self.login()
        for route_id in ("unknown", "M15"):
            res = self.client.post("/api/my-routes/", {"route_id": route_id}, format="json")
            self.assertEqual(res.status_code, 400)
        self.assertEqual(self.client.get("/api/my-routes/").json()["routes"], [])

    def test_my_routes_are_private_and_can_be_removed(self):
        demo = self.login()
        self.client.post("/api/my-routes/", {"route_id": "A"}, format="json")
        demo_token = "Bearer " + demo["token"]

        self.signup()
        self.login("rider@example.com", NEW_USER["password"])
        self.client.post("/api/my-routes/", {"route_id": "1"}, format="json")
        self.assertEqual([r["route_id"] for r in self.client.get("/api/my-routes/").json()["routes"]], ["1"])

        self.client.credentials(HTTP_AUTHORIZATION=demo_token)
        self.assertEqual([r["route_id"] for r in self.client.get("/api/my-routes/").json()["routes"]], ["A"])
        res = self.client.delete("/api/my-routes/A/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["routes"], [])

    def test_alerts_split_current_and_planned(self):
        res = self.client.get("/api/alerts/")
        self.assertEqual(res.status_code, 200)
        current = [a["header"] for a in res.json()["current"]]
        planned = [a["header"] for a in res.json()["planned"]]
        self.assertIn("Delays on the 1 train", current)
        self.assertIn("Weekend: A trains skip 34 St - Penn Station", planned)
        self.assertNotIn("Weekend: A trains skip 34 St - Penn Station", current)


class PurchaseTests(ApiTestCase):
    def buy(self, key="key-1", fare="single"):
        return self.client.post("/api/purchase/", {"fare_code": fare, "idempotency_key": key}, format="json")

    def test_requires_login(self):
        self.assertEqual(self.buy().status_code, 401)

    def test_creates_an_order_and_a_ticket(self):
        self.login()
        user = self.db.users.find_one({"email": DEMO})
        tickets_before = self.db.tickets.count_documents({"user_id": user["_id"]})
        res = self.buy()
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json()["receipt_number"].startswith("TH-"))
        self.assertEqual(res.json()["total_usd"], 3.0)
        self.assertEqual(self.db.orders.count_documents({"idempotency_key": "key-1"}), 1)
        self.assertEqual(self.db.tickets.count_documents({"user_id": user["_id"]}), tickets_before + 1)

    def test_same_key_never_charges_twice(self):
        self.login()
        first = self.buy(key="same-key")
        second = self.buy(key="same-key")
        self.assertEqual(first.json()["receipt_number"], second.json()["receipt_number"])
        self.assertEqual(self.db.orders.count_documents({"idempotency_key": "same-key"}), 1)

    def test_different_fares_have_different_totals(self):
        self.login()
        self.assertEqual(self.buy(key="a", fare="lirr").json()["total_usd"], 10.0)
        

    def test_unknown_fare_is_rejected(self):
        self.login()
        self.assertEqual(self.buy(fare="does-not-exist").status_code, 400)

    def test_missing_fields_are_rejected(self):
        self.login()
        res = self.client.post("/api/purchase/", {"fare_code": "single"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_new_account_gets_the_test_card_and_can_buy(self):
        self.signup()
        self.login("rider@example.com", NEW_USER["password"])
        self.assertEqual(self.buy().status_code, 200)
        user = self.db.users.find_one({"email": "rider@example.com"})
        self.assertEqual(len(user["payment_methods"]), 1)
        self.assertEqual(user["payment_methods"][0]["last4"], "4242")
        self.assertTrue(user["payment_methods"][0]["is_test"])

    def test_only_the_card_brand_and_last4_are_stored(self):
        self.signup()
        self.login("rider@example.com", NEW_USER["password"])
        self.buy()
        card = self.db.users.find_one({"email": "rider@example.com"})["payment_methods"][0]
        self.assertNotIn("4242424242424242", str(card))


class TripHistoryTests(ApiTestCase):
    def test_requires_login(self):
        self.assertEqual(self.client.get("/api/trips/").status_code, 401)

    def test_demo_user_sees_their_past_trips(self):
        self.login()
        res = self.client.get("/api/trips/")
        self.assertEqual(res.status_code, 200)
        trips = res.json()
        self.assertEqual(len(trips), 3)                      # the planned trip is not history
        self.assertEqual(trips[0]["origin"], "Home")
        self.assertEqual(trips[0]["destination"], "Times Sq - 42 St")
        self.assertEqual(trips[0]["mode"], "subway")
        self.assertEqual(trips[0]["line"], "1")

    def test_mode_filter(self):
        self.login()
        self.assertEqual(len(self.client.get("/api/trips/?mode=subway").json()), 3)
        self.assertEqual(self.client.get("/api/trips/?mode=bus").json(), [])

    def test_users_cannot_see_each_others_trips(self):
        self.signup()
        self.login("rider@example.com", NEW_USER["password"])
        self.assertEqual(self.client.get("/api/trips/").json(), [])
        self.assertGreater(self.db.trips.count_documents({}), 0)   # demo's trips do exist


class AdminTests(ApiTestCase):
    def test_summary_is_forbidden_for_normal_users(self):
        self.login()
        self.assertEqual(self.client.get("/api/admin/summary/").status_code, 403)

    def test_summary_needs_login(self):
        self.assertEqual(self.client.get("/api/admin/summary/").status_code, 401)

    def test_summary_for_admin(self):
        self.login(ADMIN)
        res = self.client.get("/api/admin/summary/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["stops"], 8)
        self.assertIn("active_alerts", res.json())
        self.assertIn("reports_open", res.json())

    def test_reports_are_forbidden_for_normal_users(self):
        self.login()
        self.assertEqual(self.client.get("/api/admin/reports/").status_code, 403)

    def test_a_rider_report_reaches_the_admin(self):
        self.login()
        res = self.client.post("/api/reports/", {"kind": "problem", "subject": "Gate stuck",
                                                 "message": "The gate at Times Sq will not open."}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        self.login(ADMIN)
        reports = self.client.get("/api/admin/reports/?status=received").json()
        self.assertIn("Gate stuck", [r["subject"] for r in reports])
        self.assertGreaterEqual(self.client.get("/api/admin/summary/").json()["reports_open"], 1)

    def test_report_needs_a_message(self):
        self.login()
        res = self.client.post("/api/reports/", {"subject": "Hi", "message": "  "}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_admin_can_create_an_alert_that_riders_then_see(self):
        self.login(ADMIN)
        res = self.client.post("/api/admin/alerts/", {"type": "Delay", "days": ["Monday"],
                                                      "start_time": "06:00", "end_time": "17:00"}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        self.client.credentials()          # a rider who is not logged in can still read alerts
        headers = [a["header"] for a in self.client.get("/api/alerts/").json()["current"]]
        self.assertIn("Delay on all lines", headers)

    def test_planned_work_alerts_are_listed_as_planned(self):
        self.login(ADMIN)
        self.client.post("/api/admin/alerts/", {"type": "Planned Work"}, format="json")
        self.client.credentials()
        planned = [a["header"] for a in self.client.get("/api/alerts/").json()["planned"]]
        self.assertIn("Planned Work on all lines", planned)

    def test_normal_users_cannot_create_alerts(self):
        self.login()
        res = self.client.post("/api/admin/alerts/", {"type": "Delay"}, format="json")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.db.service_alerts.count_documents({"source": "admin"}), 0)

    def test_unknown_alert_type_is_rejected(self):
        self.login(ADMIN)
        res = self.client.post("/api/admin/alerts/", {"type": "Made Up"}, format="json")
        self.assertEqual(res.status_code, 400)


SAMPLE_REPORT = {
    "current": {"temp_c": 10.0, "feels_like_c": 8.0, "conditions": "Overcast", "precip_mm": 0,
                "wind_kph": 12.0, "wind_dir": "N", "precip_chance": 20},
    "hourly": [], "daily": [], "alerts": [],
}


class EmergencyAndWeatherApiTests(ApiTestCase):
    def test_emergency_list_is_public_and_includes_police_numbers(self):
        res = self.client.get("/api/emergency/")          # no login
        self.assertEqual(res.status_code, 200)
        items = {i["key"]: i for i in res.json()["items"]}
        self.assertEqual(items["911"]["phone"], "911")
        self.assertEqual(items["nypd-non-emergency"]["category"], "police")
        self.assertEqual(items["mta-police"]["phone"], "212-878-1000")

    def test_emergency_list_is_in_display_order_with_the_disclaimer_first(self):
        keys = [i["key"] for i in self.client.get("/api/emergency/").json()["items"]]
        self.assertEqual(keys[0], "disclaimer")
        self.assertEqual(keys[1], "911")

    def test_weather_fetches_live_data_then_serves_the_cache(self):
        with patch("backend.app.api_info.weather_api.fetch_weather", return_value=SAMPLE_REPORT) as fetch:
            first = self.client.get("/api/weather/").json()
            second = self.client.get("/api/weather/").json()
        self.assertEqual(fetch.call_count, 1)             # the second request came from the cache
        self.assertEqual(first["current"]["conditions"], "Overcast")
        self.assertEqual(second["current"]["temp_c"], 10.0)
        self.assertFalse(second["stale"])

    def test_the_seeded_sample_weather_is_never_shown_as_live(self):
        with patch("backend.app.api_info.weather_api.fetch_weather", return_value=SAMPLE_REPORT) as fetch:
            res = self.client.get("/api/weather/?lat=40.76&lon=-73.99")   # the seed's area
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(res.json()["current"]["conditions"], "Overcast")

    def test_weather_failure_with_nothing_saved_returns_a_friendly_503(self):
        from database.weather_api import WeatherError
        with patch("backend.app.api_info.weather_api.fetch_weather", side_effect=WeatherError("down")):
            res = self.client.get("/api/weather/?lat=41.0&lon=-74.0")     # an area with no cache
        self.assertEqual(res.status_code, 503)
        self.assertIn("try again", res.json()["error"].lower())

    def test_weather_failure_falls_back_to_the_last_saved_report_marked_stale(self):
        from datetime import timedelta
        from database.weather_api import WeatherError
        with patch("backend.app.api_info.weather_api.fetch_weather", return_value=SAMPLE_REPORT):
            self.client.get("/api/weather/")
        old = self.db.weather_cache.find_one({"source": "open-meteo"})
        self.db.weather_cache.update_one({"_id": old["_id"]}, {"$set": {"fetched_at": old["fetched_at"] - timedelta(hours=2)}})
        with patch("backend.app.api_info.weather_api.fetch_weather", side_effect=WeatherError("down")):
            res = self.client.get("/api/weather/")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["stale"])

    def test_bad_coordinates_are_rejected(self):
        self.assertEqual(self.client.get("/api/weather/?lat=abc&lon=1").status_code, 400)
        self.assertEqual(self.client.get("/api/weather/?lat=95&lon=1").status_code, 400)


class BikeApiTests(ApiTestCase):
    FAKE = {"stations": [
        {"station_id": "s1", "name": "W 42 St & 8 Ave", "location": {"type": "Point", "coordinates": [-73.98993, 40.75757]},
         "status": "active", "available": True, "bikes_available": 12, "ebikes_available": 3, "docks_available": 32,
         "low_bikes": False, "low_docks": False, "distance_m": 312.6, "walk_minutes": 4},
        {"station_id": "s2", "name": "Offline Station", "location": {"type": "Point", "coordinates": [-73.9915, 40.7582]},
         "status": "offline", "available": False, "bikes_available": None, "ebikes_available": None,
         "docks_available": None, "distance_m": 500.0, "walk_minutes": 7},
    ], "source": {"key": "citibike_gbfs", "status": "ok", "last_success_at": None, "is_stale": True}}

    def test_is_public_and_returns_stations(self):
        with patch("backend.app.api_info.queries.nearby_bike_stations", return_value=self.FAKE):
            res = self.client.get("/api/bikes/nearby/")        # no login
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["stations"][0]["name"], "W 42 St & 8 Ave")
        self.assertEqual(data["stations"][0]["bikes"], 12)
        self.assertEqual(data["stations"][0]["distance_m"], 313)
        self.assertTrue(data["is_stale"])

    def test_offline_station_has_no_counts(self):
        with patch("backend.app.api_info.queries.nearby_bike_stations", return_value=self.FAKE):
            offline = self.client.get("/api/bikes/nearby/").json()["stations"][1]
        self.assertFalse(offline["available"])
        self.assertIsNone(offline["bikes"])
        self.assertIsNone(offline["docks"])

    def test_defaults_to_times_square_and_passes_need(self):
        with patch("backend.app.api_info.queries.nearby_bike_stations", return_value=self.FAKE) as nearby:
            self.client.get("/api/bikes/nearby/?need=ebikes")
        self.assertEqual(nearby.call_args.args[1:3], (40.7553, -73.9871))
        self.assertEqual(nearby.call_args.kwargs["need"], "ebikes")

    def test_rejects_bad_input(self):
        self.assertEqual(self.client.get("/api/bikes/nearby/?lat=abc&lon=1").status_code, 400)
        self.assertEqual(self.client.get("/api/bikes/nearby/?need=scooters").status_code, 400)


class PlacesApiTests(ApiTestCase):
    HOTEL = {"_id": "h1", "name": "Sample Midtown Hotel", "category": "hotel", "is_lodging": True,
             "location": {"type": "Point", "coordinates": [-73.9865, 40.756]}, "address": "W 43 St, New York, NY",
             "neighborhood": "Midtown", "rating": 4.2, "price_level": 3, "open_now": True,
             "distance_m": 310.4, "walk_minutes": 4}
    SHOP = {"_id": "b1", "name": "Sample Pizza Shop", "category": "restaurant", "is_lodging": False,
            "location": {"type": "Point", "coordinates": [-73.9905, 40.751]}, "address": "W 34 St, New York, NY",
            "neighborhood": "Midtown", "rating": 4.5, "price_level": 1, "open_now": None,
            "distance_m": 150.0, "walk_minutes": 2}

    def fake(self, db, lat, lon, **kwargs):
        return [dict(self.HOTEL)] if kwargs.get("lodging_only") else [dict(self.SHOP)]

    def get(self, query=""):
        with patch("backend.app.api_info.queries.nearby_places", side_effect=self.fake) as nearby:
            res = self.client.get("/api/places/nearby/" + query)       # no login
        return res, nearby

    def test_is_public_and_labels_hotels_and_businesses(self):
        res, _ = self.get()
        self.assertEqual(res.status_code, 200)
        places = res.json()["places"]
        self.assertEqual([p["name"] for p in places], ["Sample Pizza Shop", "Sample Midtown Hotel"])   # nearest first
        self.assertEqual([p["kind"] for p in places], ["business", "hotel"])
        hotel = places[1]
        self.assertEqual((hotel["lat"], hotel["lon"]), (40.756, -73.9865))
        self.assertEqual(hotel["distance_m"], 310)
        self.assertIsNone(places[0]["open_now"])

    def test_hotels_only_asks_for_lodging(self):
        res, nearby = self.get("?kind=hotels")
        self.assertEqual([p["kind"] for p in res.json()["places"]], ["hotel"])
        self.assertEqual(nearby.call_count, 1)
        self.assertTrue(nearby.call_args.kwargs["lodging_only"])

    def test_businesses_only_leaves_out_lodging_categories(self):
        res, nearby = self.get("?kind=businesses&limit=5")
        self.assertEqual([p["kind"] for p in res.json()["places"]], ["business"])
        cats = nearby.call_args.kwargs["categories"]
        self.assertIn("restaurant", cats)
        self.assertIn("park", cats)
        for lodging in ("hotel", "hostel", "motel", "bnb"):
            self.assertNotIn(lodging, cats)
        self.assertEqual(nearby.call_args.kwargs["limit"], 5)

    def test_defaults_to_times_square_and_caps_the_limit(self):
        _, nearby = self.get("?limit=500")
        self.assertEqual(nearby.call_args.args[1:3], (40.7553, -73.9871))
        self.assertEqual(nearby.call_args.kwargs["limit"], 50)

    def test_rejects_bad_input(self):
        for bad in ("?lat=abc&lon=1", "?limit=many", "?lat=95&lon=1", "?kind=spaceships"):
            res, _ = self.get(bad)
            self.assertEqual(res.status_code, 400, bad)


class SearchTests(ApiTestCase):
    def test_finds_stations_and_places_by_part_of_the_name(self):
        res = self.client.get("/api/search/?q=penn")
        self.assertEqual(res.status_code, 200)
        names = [r["name"] for r in res.json()["results"]]
        self.assertIn("34 St - Penn Station", names)
        res = self.client.get("/api/search/?q=HOTEL")
        hotel = next(r for r in res.json()["results"] if r["name"] == "Sample Midtown Hotel")
        self.assertEqual((hotel["type"], hotel["label"]), ("place", "Hotel"))

    def test_nearest_first_with_distance_and_walk_time(self):
        # standing at the A/C/E platform of 34 St - Penn Station (stop A28)
        res = self.client.get("/api/search/?q=st&lat=40.75228&lon=-73.99339")
        results = res.json()["results"]
        self.assertEqual(results[0]["id"], "A28")
        self.assertEqual((results[0]["distance_m"], results[0]["walk_minutes"]), (0, 0))
        distances = [r["distance_m"] for r in results]
        self.assertEqual(distances, sorted(distances))
        self.assertEqual(self.client.get("/api/search/?q=st&lat=abc&lon=1").status_code, 400)

    def test_leaves_out_bus_stops_and_short_queries(self):
        self.assertEqual(self.client.get("/api/search/?q=1%20Av").json()["results"], [])
        self.assertEqual(self.client.get("/api/search/?q=a").json()["results"], [])


class FootprintTests(ApiTestCase):
    def test_requires_login(self):
        self.assertEqual(self.client.get("/api/footprint/").status_code, 401)

    def test_demo_user_footprint_from_seeded_trips(self):
        self.login()
        res = self.client.get("/api/footprint/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["unit"], "kg CO2e")
        self.assertEqual(data["period"], "year")
        self.assertAlmostEqual(data["amount"], 0.42, places=2)   # 3 trips x 2.4 km x 0.058
        self.assertIsNone(data["changePercent"])                  # nothing from last year
