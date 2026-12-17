from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update

from .analytics import metrics, overlaps
from .auth import require_user
from .config import settings
from .db import database, now
from .demo import SCENARIOS, seed
from .incidents import entry, record_check
from .models import Incident, IncidentEntry, Monitor, Notification, User
from .monitors import Period, monitor_view, owned_monitor
from .notifications import emit, provider_for
from .providers import provider_named
from .schemas import IncidentAction, Preferences

router = APIRouter()


def incident_view(row, monitor):
    return {
        "id": row.id,
        "monitor_id": monitor.id,
        "monitor_name": monitor.name,
        "state": row.state,
        "severity": row.severity,
        "reason": row.reason,
        "started_at": row.started_at,
        "resolved_at": row.resolved_at,
        "acknowledged_at": row.acknowledged_at,
        "assignee": row.assignee,
        "downtime": (row.recovery_started_at if row.resolved_at else now()) - row.started_at,
    }


def monitors_for(user):
    return select(Monitor).where(
        Monitor.user_id == user.id, Monitor.demo == bool(user.preferences.get("demo"))
    )


def incidents_for(user):
    return (
        select(Incident, Monitor)
        .join(Monitor)
        .where(
            Monitor.user_id == user.id,
            Monitor.demo == bool(user.preferences.get("demo")),
        )
    )


@router.get("/dashboard")
def dashboard(period: Period = "24h", user=Depends(require_user), db=Depends(database)):
    monitors = db.scalars(monitors_for(user).order_by(Monitor.name)).all()
    ids = [item.id for item in monitors]
    incidents = db.execute(
        incidents_for(user).where(overlaps(period)).order_by(Incident.started_at.desc())
    ).all()
    events = db.scalars(
        select(Notification)
        .where(Notification.monitor_id.in_(ids))
        .order_by(Notification.created_at.desc())
        .limit(8)
    ).all()
    return {
        "counts": {
            "total": len(monitors),
            "healthy": sum(m.status == "healthy" and not m.paused for m in monitors),
            "down": sum(m.status == "down" and not m.paused for m in monitors),
            "paused": sum(m.paused for m in monitors),
            "warnings": sum(bool(m.warning) and not m.paused for m in monitors),
            "active": sum(row.state != "resolved" for row, _ in incidents),
            "resolved": sum(row.state == "resolved" for row, _ in incidents),
        },
        "monitors": [monitor_view(monitor) for monitor in monitors],
        "metrics": metrics(db, ids, period),
        "incidents": [incident_view(row, monitor) for row, monitor in incidents[:8]],
        "activity": [event.payload for event in events],
    }


@router.get("/incidents")
def list_incidents(
    state: Literal["", "open", "acknowledged", "investigating", "resolved"] = "",
    page: int = Query(1, ge=1, le=10000),
    user=Depends(require_user),
    db=Depends(database),
):
    query = incidents_for(user)
    if state:
        query = query.where(Incident.state == state)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(
        query.order_by(Incident.started_at.desc(), Incident.id).offset((page - 1) * 25).limit(25)
    )
    return {"items": [incident_view(row, monitor) for row, monitor in rows], "total": total}


def find_incident(db, user, incident_id, lock=False):
    row = db.execute(incidents_for(user).where(Incident.id == incident_id)).one_or_none()
    if not row:
        raise HTTPException(404, "Incident not found")
    incident, monitor = row
    if lock:
        owned_monitor(db, user, monitor.id, lock=True)
        db.refresh(incident)
    return incident, monitor


@router.get("/incidents/{incident_id}")
def incident_details(incident_id: str, user=Depends(require_user), db=Depends(database)):
    incident, monitor = find_incident(db, user, incident_id)
    timeline = db.scalars(
        select(IncidentEntry)
        .where(IncidentEntry.incident_id == incident_id)
        .order_by(IncidentEntry.at, IncidentEntry.id)
    ).all()
    return {
        **incident_view(incident, monitor),
        "timeline": [
            dict(at=item.at, action=item.action, note=item.note, actor=item.actor) for item in timeline
        ],
    }


@router.post("/incidents/{incident_id}/actions")
def incident_action(incident_id: str, body: IncidentAction, user=Depends(require_user), db=Depends(database)):
    incident, monitor = find_incident(db, user, incident_id, lock=True)
    actor = user.preferences.get("name") or user.email
    if incident.state == "resolved" and body.action not in {"note", "resolution_note"}:
        raise HTTPException(409, "This incident is resolved")
    if body.action in {"acknowledge", "investigate", "handle"}:
        if not incident.acknowledged_at:
            incident.acknowledged_at = now()
            emit(db, monitor, incident, "incident.acknowledged", "info")
        if body.action in {"investigate", "handle"}:
            incident.state = "investigating"
        elif incident.state == "open":
            incident.state = "acknowledged"
        if body.action == "handle":
            incident.assignee = actor
    if body.action == "assign":
        incident.assignee = body.assignee
    if body.action == "escalate":
        incident.severity = "critical"
    if body.action in {"note", "resolution_note"} and not body.note.strip():
        raise HTTPException(422, "Enter a note")
    entry(db, incident, body.action, body.note, actor)
    db.commit()
    return incident_view(incident, monitor)


def notification_view(item, acknowledged=None):
    return {
        **item.payload,
        "status": item.status,
        "attempts": item.attempts,
        "dispatched_at": item.dispatched_at,
        "error": item.error,
        "acknowledged_at": item.acknowledged_at or acknowledged,
        "provider": item.provider,
    }


@router.get("/notifications")
def notifications(
    status: Literal["", "pending", "sending", "delivered", "failed", "skipped"] = "",
    page: int = Query(1, ge=1, le=10000),
    user=Depends(require_user),
    db=Depends(database),
):
    query = (
        select(Notification, Incident.acknowledged_at)
        .select_from(Notification)
        .join(Monitor, Notification.monitor_id == Monitor.id)
        .outerjoin(Incident, Notification.incident_id == Incident.id)
        .where(Monitor.user_id == user.id, Monitor.demo == bool(user.preferences.get("demo")))
    )
    if status:
        query = query.where(Notification.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(
        query.order_by(Notification.created_at.desc(), Notification.id).offset((page - 1) * 25).limit(25)
    )
    return {"items": [notification_view(row, ack) for row, ack in rows], "total": total}


@router.post("/notifications/{notification_id}/{action}")
def notification_action(
    notification_id: str,
    action: Literal["acknowledge", "retry"],
    user=Depends(require_user),
    db=Depends(database),
):
    ids = monitors_for(user).with_only_columns(Monitor.id)
    item = db.scalar(
        update(Notification)
        .where(Notification.id == notification_id, Notification.monitor_id.in_(ids))
        .values(id=Notification.id)
        .returning(Notification)
    )
    if not item:
        raise HTTPException(404, "Notification not found")
    if action == "retry":
        if item.status != "failed":
            raise HTTPException(409, "Only failed deliveries can be retried")
        item.status = "pending"
        item.attempts = 0
        item.next_attempt = now()
        item.error = None
    else:
        item.acknowledged_at = item.acknowledged_at or now()
    db.commit()
    return notification_view(item)


@router.put("/settings")
def preferences(body: Preferences, user=Depends(require_user), db=Depends(database)):
    try:
        ZoneInfo(body.timezone)
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "Enter a valid IANA timezone") from None
    if body.demo and not settings.demo_enabled:
        raise HTTPException(403, "Demo mode is disabled")
    if not settings.min_interval <= body.default_interval or body.retention_days > settings.retention_days:
        raise HTTPException(422, "Preference exceeds deployment limits")
    db.execute(update(User).where(User.id == user.id).values(id=User.id))
    if body.demo:
        seed(db, user.id)
    user.preferences = body.model_dump()
    db.commit()
    return user.preferences


@router.post("/settings/test-provider")
def test_provider(user=Depends(require_user)):
    name = provider_for(user.email, user.preferences.get("demo"))
    try:
        connected = provider_named(name).test()
    except Exception:
        connected = False
    return {
        "provider": name,
        "connected": connected,
        "channel": settings.m91_channel if name == "m91" and connected else None,
    }


@router.post("/demo/{monitor_id}/{scenario}")
def simulate(monitor_id: str, scenario: str, user=Depends(require_user), db=Depends(database)):
    if not settings.demo_enabled or not user.preferences.get("demo"):
        raise HTTPException(403, "Enable demo mode first")
    monitor = owned_monitor(db, user, monitor_id, lock=True)
    if not monitor.demo or scenario not in SCENARIOS:
        raise HTTPException(404, "Simulation not available")
    if scenario == "ssl_expired" and monitor.kind != "ssl":
        raise HTTPException(422, "Select the SSL demo monitor")
    if scenario == "heartbeat_missed" and monitor.kind != "heartbeat":
        raise HTTPException(422, "Select the heartbeat demo monitor")
    result = SCENARIOS[scenario]
    if scenario == "recover":
        from .checkers import Result

        certificate = None
        if monitor.kind == "ssl":
            certificate = {
                "domain": monitor.config["target_host"],
                "issuer": "UptimeGuard Demo CA",
                "valid": True,
                "expires": now() + 90 * 86400,
                "valid_from": now(),
                "days": 90,
            }
        result = Result(
            True,
            200 if monitor.kind in {"http", "api", "keyword", "body"} else None,
            126 if monitor.kind != "heartbeat" else None,
            certificate=certificate,
        )
        if monitor.kind == "heartbeat":
            monitor.heartbeat_at = now()
    key = "recovery_threshold" if result.ok else "failure_threshold"
    for _ in range(monitor.config[key]):
        record_check(db, monitor, result, now())
        db.flush()
    db.commit()
    return monitor_view(monitor)


@router.get("/status/{slug}", tags=["Public status"])
def public_status(slug: str, db=Depends(database)):
    user = db.scalar(select(User).where(User.slug == slug))
    if not user:
        raise HTTPException(404, "Status page not found")
    monitors = db.scalars(
        select(Monitor)
        .where(Monitor.user_id == user.id, Monitor.public, ~Monitor.demo)
        .order_by(Monitor.name)
    ).all()
    ids = [item.id for item in monitors]
    data = metrics(db, ids, "30d")
    rows = db.execute(
        select(Incident, Monitor.name)
        .join(Monitor)
        .where(
            Incident.monitor_id.in_(ids),
            overlaps("30d"),
        )
        .order_by(Incident.started_at.desc())
        .limit(50)
    )
    services = [
        dict(
            id=item.id,
            name=item.name,
            status="paused" if item.paused else item.status,
            history=[dict(at=p["at"], uptime=p["uptime"]) for p in data["timelines"][item.id]],
        )
        for item in monitors
    ]
    return {
        "services": services,
        "updated_at": max(
            (stamp or 0 for m in monitors for stamp in (m.last_failure, m.last_success)),
            default=0,
        )
        or None,
        "incidents": [
            dict(
                service=name,
                state="resolved" if row.resolved_at else "open",
                started_at=row.started_at,
                resolved_at=row.resolved_at,
            )
            for row, name in rows
        ],
    }
