import uuid
from datetime import datetime, timedelta, timezone

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from database import queries
from database.db import get_db
from . import llm


def _is_admin(request):
    return request.user.doc.get("role") == "admin"


def _brief_alert(a):
    periods = a.get("active_periods") or [{}]
    return {"alert_id": a.get("alert_id"), "header": a.get("header"), "description": a.get("description", ""),
            "effect": a.get("effect"), "severity": a.get("severity"), "is_planned": a.get("is_planned", False),
            "route_ids": a.get("route_ids", []), "start": periods[0].get("start")}


@api_view(["GET"])
def alerts(request):
    """GET /api/alerts/  - current disruptions and planned work."""
    data = queries.alerts_list(get_db())
    return Response({"current": [_brief_alert(a) for a in data["current"]],
                     "planned": [_brief_alert(a) for a in data["planned"]]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def trips(request):
    """GET /api/trips/?mode=subway  - the signed-in user's past trips, newest first."""
    mode = request.query_params.get("mode") or None
    out = []
    for t in queries.trip_history(get_db(), request.user.id, mode=mode, limit=30):
        legs = t.get("legs") or []
        main = next((l for l in legs if l.get("mode") not in ("walk", "bike")), legs[0] if legs else {})
        out.append({"id": t.get("_id"),
                    "origin": (t.get("origin") or {}).get("name"),
                    "destination": (t.get("destination") or {}).get("name"),
                    "mode": main.get("mode"),
                    "line": main.get("line_name") or main.get("route_id"),
                    "depart_at": t.get("depart_at")})
    return Response(out)

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def footprint(request):
    """GET /api/footprint/ - this year's CO2 vs last year's, from the user's completed trips."""
    year = queries.now().year
    totals = {year: 0.0, year - 1: 0.0}
    for t in queries.trip_history(get_db(), request.user.id, limit=5000):
        when = t.get("depart_at")
        if when is not None and when.year in totals:
            totals[when.year] += t.get("co2_kg") or 0

    this_kg, last_kg = totals[year], totals[year - 1]
    change = round((this_kg - last_kg) / last_kg * 100) if last_kg > 0 else None
    return Response({"amount": round(this_kg, 2), "unit": "kg CO2e", "period": "year",
                     "changePercent": change})

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def report_issue(request):
    """POST /api/reports/  {kind, subject, message}  - a rider reports a problem."""
    message = (request.data.get("message") or "").strip()
    if not message:
        return Response({"error": "Describe the problem first."}, status=400)
    kind = request.data.get("kind") or "problem"
    subject = (request.data.get("subject") or "").strip()
    rid = queries.create_support_request(get_db(), request.user.id, kind, message, subject=subject)
    return Response({"id": rid}, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def admin_summary(request):
    """GET /api/admin/summary/  - numbers for the admin dashboard (admins only)."""
    if not _is_admin(request):
        return Response({"error": "Admins only."}, status=403)
    db = get_db()
    return Response({"stops": db.stops.count_documents({}),
                     "active_alerts": len(queries.active_alerts(db)),
                     "reports_open": db.support_requests.count_documents({"status": "open"})})


REPORT_STATUS = {"received": "open", "in_progress": "in_progress"}


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def admin_reports(request):
    """GET /api/admin/reports/?status=received|in_progress  (admins only)."""
    if not _is_admin(request):
        return Response({"error": "Admins only."}, status=403)
    status = REPORT_STATUS.get(request.query_params.get("status"))
    q = {"status": status} if status else {}
    rows = get_db().support_requests.find(q).sort("created_at", -1).limit(50)
    return Response([{"id": str(r["_id"]), "kind": r.get("kind"), "subject": r.get("subject") or "",
                      "message": r.get("message"), "status": r.get("status"),
                      "created_at": r.get("created_at")} for r in rows])


ALERT_TYPES = {  # label shown in the app -> (effect, is_planned)
    "Service Change": ("reroute", False),
    "Delay": ("delay", False),
    "Planned Work": ("planned_work", True),
    "Elevator Outage": ("elevator_outage", False),
}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def admin_create_alert(request):
    """POST /api/admin/alerts/  {type, days, start_time, end_time}  (admins only)."""
    if not _is_admin(request):
        return Response({"error": "Admins only."}, status=403)
    kind = request.data.get("type")
    if kind not in ALERT_TYPES:
        return Response({"error": "Choose a type of alert."}, status=400)
    days = request.data.get("days") or []
    start_t = request.data.get("start_time") or "06:00"
    end_t = request.data.get("end_time") or "17:00"
    effect, planned = ALERT_TYPES[kind]
    t = queries.now()
    # The database has no repeat-schedule field yet, so the days and times go in the description
    # and the alert is active for the next 7 days.
    get_db().service_alerts.insert_one({
        "alert_id": "admin-" + uuid.uuid4().hex[:8],
        "header": kind + " on all lines",
        "description": "Applies " + (", ".join(days) if days else "every day") + " from " + start_t + " to " + end_t + ".",
        "effect": effect, "severity": "warning", "is_planned": planned,
        "route_ids": [], "stop_ids": [],
        "active_periods": [{"start": t, "end": t + timedelta(days=7)}],
        "source": "admin", "updated_at": t,
    })
    return Response({"ok": True}, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def chatbot(request):
    """POST /api/chatbot/  {message, history}  - ask the assistant how the app works."""
    raw = request.data.get("history")
    raw = raw if isinstance(raw, list) else []
    history = [{"role": m["role"], "content": m["content"]} for m in raw
               if isinstance(m, dict) and m.get("role") in ("user", "assistant")
               and isinstance(m.get("content"), str)][-10:]
    while history and history[0]["role"] == "assistant":
        history.pop(0)  # the conversation must start with a user message
    try:
        result = llm.safe_chat(request.data.get("message") or "", history)
    except ValueError as e:
        return Response({"error": str(e)}, status=400)
    return Response(result)