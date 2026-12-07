import math
import re
from datetime import timedelta

from rest_framework.decorators import api_view
from rest_framework.response import Response

from database import queries, weather_api
from database.db import get_db
from database.schemas import BUSINESS_CATEGORIES, LODGING

# Times Square. Used when the app does not send a location.
DEFAULT_LAT, DEFAULT_LON = 40.7580, -73.9855
CACHE_MINUTES = 30


@api_view(["GET"])
def emergency(request):
    """GET /api/emergency/  - public help numbers (911, police, MTA Police, ...), in display order."""
    data = queries.emergency_info(get_db())
    return Response({"items": [{"key": i.get("key"), "name": i.get("name"), "category": i.get("category"),
                                "phone": i.get("phone"), "sms": i.get("sms"), "url": i.get("url"),
                                "when_to_use": i.get("when_to_use", "")} for i in data["items"]],
                     "updated_at": data["updated_at"]})


def _fresh(cached):
    """True if the cache holds a live report that is under CACHE_MINUTES old. The seed's sample report
    has a different source, so it is never served as real weather."""
    if not cached or cached.get("source") != weather_api.SOURCE or not cached.get("fetched_at"):
        return False
    fetched = cached["fetched_at"]
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=queries.now().tzinfo)
    return queries.now() - fetched < timedelta(minutes=CACHE_MINUTES)


def _public(report, stale=False):
    return {"current": report.get("current", {}), "hourly": report.get("hourly", []),
            "daily": report.get("daily", []), "alerts": report.get("alerts", []),
            "advice": weather_api.trip_advice(report), "updated_at": report.get("fetched_at"),
            "source": report.get("source"), "stale": stale}


@api_view(["GET"])
def weather(request):
    """GET /api/weather/?lat=40.76&lon=-73.99  - live weather, cached for 30 minutes per area.

    If the weather source is down, the last saved report is returned with stale=true."""
    try:
        lat = float(request.query_params.get("lat", DEFAULT_LAT))
        lon = float(request.query_params.get("lon", DEFAULT_LON))
    except ValueError:
        return Response({"error": "lat and lon must be numbers."}, status=400)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return Response({"error": "That location is out of range."}, status=400)

    db = get_db()
    cached = queries.cached_weather(db, lat, lon)
    if _fresh(cached):
        return Response(_public(cached))
    try:
        report = weather_api.fetch_weather(lat, lon)
    except weather_api.WeatherError:
        if cached and cached.get("source") == weather_api.SOURCE:
            return Response(_public(cached, stale=True))
        return Response({"error": "Weather is unavailable right now. Please try again."}, status=503)
    queries.save_weather(db, lat, lon, report["current"], report["hourly"], report["daily"],
                         report["alerts"], source=weather_api.SOURCE)
    return Response(_public(queries.cached_weather(db, lat, lon)))


BIKE_NEEDS = ("bikes", "ebikes", "docks")


@api_view(["GET"])
def nearby_bikes(request):
    """GET /api/bikes/nearby/?lat=&lon=&need=bikes|ebikes|docks  - nearest Citi Bike stations.

    Defaults to Times Square, like /api/stops/nearby/. Offline stations come back with
    available=false and no bike or dock counts."""
    try:
        lat = float(request.query_params.get("lat", 40.7553))
        lon = float(request.query_params.get("lon", -73.9871))
    except ValueError:
        return Response({"error": "lat and lon must be numbers."}, status=400)
    need = request.query_params.get("need") or None
    if need is not None and need not in BIKE_NEEDS:
        return Response({"error": "need must be bikes, ebikes or docks."}, status=400)

    data = queries.nearby_bike_stations(get_db(), lat, lon, max_meters=3000, need=need)
    source = data["source"]
    return Response({
        "stations": [{
            "station_id": s.get("station_id"), "name": s.get("name"),
            "lon": s["location"]["coordinates"][0], "lat": s["location"]["coordinates"][1],
            "available": s.get("available", False),
            "bikes": s.get("bikes_available"), "ebikes": s.get("ebikes_available"),
            "docks": s.get("docks_available"),
            "low_bikes": s.get("low_bikes", False), "low_docks": s.get("low_docks", False),
            "distance_m": round(s.get("distance_m", 0)), "walk_minutes": s.get("walk_minutes"),
        } for s in data["stations"]],
        "is_stale": source["is_stale"],
        "last_updated": source["last_success_at"],
    })


PLACE_KINDS = ("hotels", "businesses", "all")
OTHER_CATEGORIES = [c for c in BUSINESS_CATEGORIES if c not in LODGING]   # everything that is not a place to stay


@api_view(["GET"])
def nearby_places(request):
    """GET /api/places/nearby/?lat=&lon=&kind=hotels|businesses|all&limit=25  - hotels and other local businesses.

    Defaults to Times Square, like /api/stops/nearby/. With kind=all the limit applies to hotels and
    to businesses separately, so a block of restaurants can never push every hotel off the map.
    open_now is null when the place has no opening hours on file."""
    try:
        lat = float(request.query_params.get("lat", 40.7553))
        lon = float(request.query_params.get("lon", -73.9871))
        limit = int(request.query_params.get("limit", 25))
    except ValueError:
        return Response({"error": "lat and lon must be numbers and limit a whole number."}, status=400)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return Response({"error": "That location is out of range."}, status=400)
    kind = request.query_params.get("kind", "all")
    if kind not in PLACE_KINDS:
        return Response({"error": "kind must be hotels, businesses or all."}, status=400)
    limit = max(1, min(limit, 50))

    db = get_db()
    found = []
    if kind in ("hotels", "all"):
        found += queries.nearby_places(db, lat, lon, lodging_only=True, limit=limit)
    if kind in ("businesses", "all"):
        found += queries.nearby_places(db, lat, lon, categories=OTHER_CATEGORIES, limit=limit)
    found.sort(key=lambda p: p.get("distance_m", 0))
    return Response({"places": [{
        "id": p.get("_id"), "name": p.get("name"), "category": p.get("category"),
        "kind": "hotel" if (p.get("is_lodging") or p.get("category") in LODGING) else "business",
        "lon": p["location"]["coordinates"][0], "lat": p["location"]["coordinates"][1],
        "address": p.get("address"), "neighborhood": p.get("neighborhood"),
        "rating": p.get("rating"), "price_level": p.get("price_level"), "open_now": p.get("open_now"),
        "distance_m": round(p.get("distance_m", 0)), "walk_minutes": p.get("walk_minutes"),
    } for p in found]})


SEARCH_LIMIT = 8          # results shown under the search bar
SEARCH_CANDIDATES = 50    # matches of each kind looked at before keeping the nearest SEARCH_LIMIT


def _distance_m(lat1, lon1, lat2, lon2):
    """Straight-line distance in meters (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371000 * 2 * math.asin(math.sqrt(a))


@api_view(["GET"])
def search(request):
    """GET /api/search/?q=penn&lat=&lon=  - Home search bar: subway and LIRR stations, hotels and businesses
    whose name matches, nearest first, each with distance_m and walk_minutes.

    lat/lon default to Times Square, like /api/stops/nearby/. Bus stops are left out: there are
    ~13,000 of them and they would crowd out everything else."""
    text = (request.query_params.get("q") or "").strip()
    try:
        lat = float(request.query_params.get("lat", 40.7553))
        lon = float(request.query_params.get("lon", -73.9871))
    except ValueError:
        return Response({"error": "lat and lon must be numbers."}, status=400)
    if len(text) < 2:
        return Response({"results": []})
    db = get_db()
    name = {"$regex": re.escape(text), "$options": "i"}
    results = [{
        "id": s["stop_id"], "type": "station", "name": s["name"],
        "label": "LIRR station" if s.get("agency") == "LIRR" else "Subway · " + " ".join(s.get("route_ids", [])),
        "lon": s["location"]["coordinates"][0], "lat": s["location"]["coordinates"][1],
    } for s in db.stops.find({"name": name, "$or": [{"mode": "subway"}, {"agency": "LIRR"}]}).limit(SEARCH_CANDIDATES)]
    results += [{
        "id": str(p["_id"]), "type": "place", "name": p["name"],
        "label": "Hotel" if (p.get("is_lodging") or p.get("category") in LODGING) else (p.get("category") or "place").title(),
        "lon": p["location"]["coordinates"][0], "lat": p["location"]["coordinates"][1],
    } for p in db.businesses.find({"name": name, "location": {"$exists": True}}).limit(SEARCH_CANDIDATES)]
    for r in results:
        r["distance_m"] = round(_distance_m(lat, lon, r["lat"], r["lon"]))
        r["walk_minutes"] = math.ceil(r["distance_m"] / queries.WALK_M_PER_MIN)
    results.sort(key=lambda r: r["distance_m"])
    return Response({"results": results[:SEARCH_LIMIT]})