import re

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from database import accounts, mta_realtime, queries
from database.db import get_db, ping


@api_view(["GET"])
def health(request):
    """GET /api/health/ - confirms Django is up and MongoDB is reachable."""
    try:
        ping()
    except Exception:
        return Response({"status": "degraded", "mongodb": "unreachable"}, status=503)
    return Response({"status": "ok", "mongodb": "ok"})


@api_view(["POST"])
def signup(request):
    """POST /api/signup/  {name, email, password, confirm}"""
    data = request.data
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    password = data.get("password") or ""
    if not name:
        return Response({"error": "Enter your full name."}, status=400)
    if "confirm" in data and password != data.get("confirm"):
        return Response({"error": "Passwords do not match."}, status=400)
    try:
        db = get_db()
        _, verify_token = accounts.create_user(db, email, password, name)
        # DEMO ONLY: email sending isn't built, so we "click" the verification link for the user.
        accounts.verify_email(db, verify_token)
    except accounts.AccountError as exc:
        return Response({"error": str(exc)}, status=400)
    return Response({"ok": True}, status=201)


@api_view(["POST"])
def login(request):
    """POST /api/login/  {email, password}  ->  {token, user}"""
    email = (request.data.get("email") or "").strip()
    password = request.data.get("password") or ""
    try:
        token, user = accounts.sign_in(get_db(), email, password, device="app")
    except accounts.AccountError as exc:
        return Response({"error": str(exc)}, status=400)
    return Response({"token": token,
                        "user": {"display_name": user.get("display_name"), "email": user.get("email"),
                                 "role": user.get("role")}})


@api_view(["POST"])
def logout(request):
    """POST /api/logout/  (send the Bearer token)"""
    if request.auth:
        accounts.sign_out(get_db(), request.auth)
    return Response({"ok": True})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    """GET /api/me/  - who is signed in"""
    doc = request.user.doc
    return Response({"display_name": doc.get("display_name"), "email": doc.get("email")})


@api_view(["GET"])
def nearby_stops(request):
    """GET /api/stops/nearby/?lat=&lon=  - defaults to Times Square, like the Figma."""
    try:
        lat = float(request.query_params.get("lat", 40.7553))
        lon = float(request.query_params.get("lon", -73.9871))
    except ValueError:
        return Response({"error": "lat and lon must be numbers."}, status=400)
    stops = queries.nearby_stops(get_db(), lat, lon, max_meters=6000)
    return Response([
        {"stop_id": s.get("stop_id"), "name": s.get("name"), "mode": s.get("mode"),
         "route_ids": s.get("route_ids", []), "walk_minutes": s.get("walk_minutes"),
         "distance_m": round(s.get("distance_m", 0))}
        for s in stops
    ])


def _route_lines(route, stops_by_id):
    """A route's lines: its saved shape, or else a line through its ordered stops."""
    shape = route.get("shape") or {}
    lines = shape.get("coordinates") or []
    if shape.get("type") == "LineString" and lines:
        lines = [lines]
    if lines:
        return lines
    seen = set()
    for direction in route.get("directions", []):
        points = [stops_by_id[i]["location"]["coordinates"]
                  for i in direction.get("stop_ids", []) if i in stops_by_id]
        key = tuple(map(tuple, points))
        if len(points) > 1 and key not in seen and key[::-1] not in seen:
            seen.add(key)
            lines.append(points)
    return lines


@api_view(["GET"])
def map_layer(request):
    """GET /api/map/?agency=LIRR  - all stations and lines for the map (agency=all for every mode)."""
    agency = request.query_params.get("agency", "LIRR")
    data = queries.map_layer(get_db(), agency)
    stops_by_id = {s["stop_id"]: s for s in data["stops"]}
    return Response({
        "stops": [{"stop_id": s["stop_id"], "name": s["name"],
                   "lon": s["location"]["coordinates"][0], "lat": s["location"]["coordinates"][1],
                   "route_ids": s.get("route_ids", []), "accessible": s.get("wheelchair_accessible", False)}
                  for s in data["stops"]],
        "routes": [{"route_id": r["route_id"], "name": r.get("long_name") or r["short_name"],
                    "color": r.get("color", "#4D5357"), "text_color": r.get("text_color", "#FFFFFF"),
                    "lines": _route_lines(r, stops_by_id)}
                   for r in data["routes"]],
    })


# Routes a rider can put on My Map: subway lines and LIRR branches
MY_MAP_ROUTES = {"$or": [{"mode": "subway"}, {"agency": "LIRR"}]}


def _find_my_map_route(db, text):
    """What the rider typed or tapped: a route id ("A", "lirr-1", any case) or an LIRR branch name ("Babylon")."""
    return db.routes.find_one({"$and": [MY_MAP_ROUTES, {"$or": [
        {"route_id": {"$in": [text, text.upper(), text.lower()]}},
        {"agency": "LIRR", "short_name": {"$regex": "^" + re.escape(text) + "$", "$options": "i"}},
    ]}]})


def _my_route_map(db, user):
    followed_ids = user.doc.get("notifications", {}).get("followed_route_ids", [])
    routes = list(db.routes.find({"route_id": {"$in": followed_ids}, **MY_MAP_ROUTES}))
    routes_by_id = {route["route_id"]: route for route in routes}
    routes = [routes_by_id[route_id] for route_id in followed_ids if route_id in routes_by_id]
    route_ids = [route["route_id"] for route in routes]
    stops = list(db.stops.find({"route_ids": {"$in": route_ids}, **MY_MAP_ROUTES})) if route_ids else []
    stops_by_id = {stop["stop_id"]: stop for stop in stops}

    map_routes = []
    for route in routes:
        route_stops = [stop for stop in stops if route["route_id"] in stop.get("route_ids", [])]
        shape = route.get("shape") or {}
        lines = shape.get("coordinates") or []
        if shape.get("type") == "LineString" and lines:
            lines = [lines]
        if not lines:
            lines = []
            for direction in route.get("directions", []):
                points = [
                    stops_by_id[stop_id]["location"]["coordinates"]
                    for stop_id in direction.get("stop_ids", [])
                    if stop_id in stops_by_id
                    and route["route_id"] in stops_by_id[stop_id].get("route_ids", [])
                ]
                if len(points) > 1:
                    lines.append(points)

        map_routes.append({
            "route_id": route["route_id"],
            "short_name": route["short_name"],
            "name": route.get("long_name") or route["short_name"],
            "color": route.get("color", "#4D5357"),
            "text_color": route.get("text_color", "#FFFFFF"),
            "lines": lines,
            "directions": list(dict.fromkeys(
                direction.get("headsign", "")
                for direction in route.get("directions", [])
                if direction.get("headsign")
            )),
            "stop_count": len(route_stops),
        })

    alerts = queries.active_alerts(db, route_ids=route_ids) if route_ids else []
    return {
        "routes": map_routes,
        "stops": [
            {"stop_id": stop["stop_id"], "name": stop["name"],
             "lon": stop["location"]["coordinates"][0], "lat": stop["location"]["coordinates"][1],
             "route_ids": [route_id for route_id in stop.get("route_ids", []) if route_id in route_ids],
             "accessible": stop.get("wheelchair_accessible", False)}
            for stop in stops
        ],
        "alerts": [
            {"alert_id": alert.get("alert_id"), "header": alert.get("header"),
             "description": alert.get("description", ""), "effect": alert.get("effect"),
             "severity": alert.get("severity"), "route_ids": alert.get("route_ids", [])}
            for alert in alerts
        ],
        "available_routes": [
            {"route_id": route["route_id"], "short_name": route["short_name"],
             "name": route.get("long_name") or route["short_name"],
             "color": route.get("color", "#4D5357")}
            for route in list(db.routes.find({"mode": "subway"}).sort("short_name", 1))
            + list(db.routes.find({"agency": "LIRR"}).sort("short_name", 1))
        ],
    }


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def my_routes(request):
    """Manage a rider's saved subway lines and LIRR branches and return their map data."""
    db = get_db()
    if request.method == "POST":
        text = (request.data.get("route_id") or "").strip()
        route = _find_my_map_route(db, text) if text else None
        if not route:
            return Response({"error": "Choose a subway line or LIRR branch from the list."}, status=400)
        db.users.update_one(
            {"_id": accounts.oid(request.user.id)},
            {"$addToSet": {"notifications.followed_route_ids": route["route_id"]}},
        )
        request.user.doc = db.users.find_one({"_id": accounts.oid(request.user.id)})
    return Response(_my_route_map(db, request.user))


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def my_route_detail(request, route_id):
    """Remove a route from the signed-in rider's map."""
    db = get_db()
    db.users.update_one(
        {"_id": accounts.oid(request.user.id)},
        {"$pull": {"notifications.followed_route_ids": {"$in": [route_id, route_id.upper(), route_id.lower()]}}},
    )
    request.user.doc = db.users.find_one({"_id": accounts.oid(request.user.id)})
    return Response(_my_route_map(db, request.user))


@api_view(["GET"])
def fares(request):
    """GET /api/fares/  - the tickets people can buy."""
    items = queries.fare_products(get_db(), include_reduced=False)
    return Response([
        {"code": f["code"], "name": f["name"], "price_usd": f["price_usd"],
         "description": f.get("description", "")}
        for f in items
    ])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def purchase(request):
    """POST /api/purchase/  {fare_code, idempotency_key}  - simulated payment, test card only."""
    fare_code = request.data.get("fare_code")
    key = request.data.get("idempotency_key")
    if not fare_code or not key:
        return Response({"error": "Choose a ticket first."}, status=400)
    db = get_db()
    user_id = request.user.id
    methods = request.user.doc.get("payment_methods") or []
    try:
        if not methods:
            # DEMO: give the account the Stripe 4242 test card so the purchase can go through
            method_id = accounts.add_payment_method(db, user_id, "4242424242424242", 12, 2030, label="Demo Card")
        else:
            method_id = next((m["id"] for m in methods if m.get("is_default")), methods[0]["id"])
        order = queries.purchase_tickets(db, user_id, [{"fare_code": fare_code, "quantity": 1}], method_id, key)
    except ValueError as exc:   # includes AccountError
        return Response({"error": str(exc)}, status=400)
    if order.get("status") != "succeeded":
        return Response({"error": order.get("failure_reason") or "Payment failed."}, status=400)
    return Response({"receipt_number": order["receipt_number"], "total_usd": order["total_usd"],
                     "ticket": order["items"][0]["name"], "created_at": order["created_at"]})

@api_view(["GET"])
def arrivals(request):
    """GET /api/arrivals/?stop_id=127  - next trains at a subway station, live from the MTA."""
    stop_id = (request.query_params.get("stop_id") or "").strip()
    if not stop_id:
        return Response({"error": "stop_id is required."}, status=400)
    data = mta_realtime.arrivals_for_stop(get_db(), stop_id)
    if data is None:
        return Response({"error": "Unknown stop."}, status=404)
    return Response({
        "stop_id": data["stop_id"], "name": data.get("name"), "live": data["live"], "error": data.get("error"),
        "arrivals": [{"route_id": a["route_id"], "direction_id": a["direction_id"], "destination": a["destination"],
                      "minutes": a["minutes"], "arrival_at": a["arrival_at"], "scheduled_at": a["scheduled_at"],
                      "is_live": a["is_live"]} for a in data["arrivals"]],
    })
