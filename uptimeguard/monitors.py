import json
import secrets
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, update

from .analytics import metrics
from .auth import client_ip, digest, limit, require_user
from .checkers import Result
from .config import settings
from .db import database, now
from .incidents import record_check
from .models import Check, Incident, Monitor, User
from .schemas import MonitorInput

router = APIRouter(tags=["Monitors"])
Period = Literal["24h", "7d", "30d"]
SECRET_KEYS = {"url", "headers", "body", "expected_text"}


def monitor_view(monitor):
    host = monitor.config.get("target_host")
    return {
        "id": monitor.id,
        "name": monitor.name,
        "kind": monitor.kind,
        "target_host": host,
        "status": "paused" if monitor.paused else monitor.status,
        "paused": monitor.paused,
        "demo": monitor.demo,
        "public": monitor.public,
        "created_at": monitor.created_at,
        "last_success": monitor.last_success,
        "last_failure": monitor.last_failure,
        "next_check": None if monitor.demo or monitor.paused else monitor.next_check,
        "heartbeat_at": monitor.heartbeat_at,
        "certificate": monitor.certificate,
        "warning": monitor.warning,
        "config": {key: value for key, value in monitor.config.items() if key != "target_host"},
    }


def owned_monitor(db, user, monitor_id, lock=False):
    filters = (Monitor.id == monitor_id, Monitor.user_id == user.id)
    query = (
        update(Monitor).where(*filters).values(id=Monitor.id).returning(Monitor)
        if lock
        else (select(Monitor).where(*filters))
    )
    monitor = db.scalar(query)
    if not monitor:
        raise HTTPException(404, "Monitor not found")
    return monitor


def configure(monitor, body):
    config = body.model_dump(exclude=SECRET_KEYS | {"name", "kind", "public"})
    fields = body.model_dump(include=SECRET_KEYS)
    old = json.loads(settings.cipher.decrypt(monitor.secret.encode())) if monitor.secret else {}
    for key in SECRET_KEYS:
        if key not in body.model_fields_set:
            fields[key] = old.get(key)
    config["target_host"] = (
        urlsplit(fields["url"]).hostname if fields["url"] and body.kind != "heartbeat" else None
    )
    monitor.config = config
    monitor.secret = (
        settings.cipher.encrypt(json.dumps(fields).encode()).decode() if body.kind != "heartbeat" else None
    )
    monitor.name = body.name
    monitor.kind = body.kind
    monitor.public = body.public


def rotate(monitor):
    token = secrets.token_urlsafe(32)
    monitor.heartbeat_hash = digest(token)
    return f"{settings.app_url.rstrip('/')}/api/heartbeat/{token}"


@router.get("/monitors")
def list_monitors(
    q: str = Query("", max_length=100),
    status: str = "",
    kind: str = "",
    sort: Literal["name", "newest", "status"] = "newest",
    page: int = Query(1, ge=1, le=10000),
    size: int = Query(25, ge=1, le=100),
    user=Depends(require_user),
    db=Depends(database),
):
    stmt = select(Monitor).where(
        Monitor.user_id == user.id, Monitor.demo == bool(user.preferences.get("demo"))
    )
    if q:
        stmt = stmt.where(Monitor.name.icontains(q, autoescape=True))
    if status == "paused":
        stmt = stmt.where(Monitor.paused.is_(True))
    elif status:
        stmt = stmt.where(Monitor.paused.is_(False), Monitor.status == status)
    if kind:
        stmt = stmt.where(Monitor.kind == kind)
    order = {"name": func.lower(Monitor.name), "newest": Monitor.created_at.desc(), "status": Monitor.status}
    count = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(order[sort], Monitor.id).offset((page - 1) * size).limit(size))
    return {"items": [monitor_view(row) for row in rows], "total": count}


@router.post("/monitors", status_code=201)
def create_monitor(body: MonitorInput, user=Depends(require_user), db=Depends(database)):
    if user.preferences.get("demo"):
        raise HTTPException(409, "Turn off demo mode to add a real monitor")
    db.execute(update(User).where(User.id == user.id).values(id=User.id))
    count = db.scalar(
        select(func.count()).select_from(Monitor).where(Monitor.user_id == user.id, ~Monitor.demo)
    )
    if count >= settings.max_monitors:
        raise HTTPException(409, "Monitor limit reached")
    monitor = Monitor(user_id=user.id)
    configure(monitor, body)
    url = rotate(monitor) if body.kind == "heartbeat" else None
    db.add(monitor)
    db.commit()
    return {**monitor_view(monitor), "heartbeat_url": url}


@router.get("/monitors/{monitor_id}")
def details(
    monitor_id: str,
    period: Period = "24h",
    page: int = Query(1, ge=1, le=10000),
    user=Depends(require_user),
    db=Depends(database),
):
    monitor = owned_monitor(db, user, monitor_id)
    checks = select(Check).where(Check.monitor_id == monitor_id)
    rows = db.scalars(checks.order_by(Check.at.desc(), Check.id.desc()).offset((page - 1) * 25).limit(25))
    incidents = db.scalars(
        select(Incident)
        .where(Incident.monitor_id == monitor_id)
        .order_by(Incident.started_at.desc())
        .limit(20)
    )
    return {
        **monitor_view(monitor),
        "metrics": metrics(db, [monitor_id], period),
        "checks": [
            dict(
                at=row.at, ok=row.ok, status_code=row.status_code, latency_ms=row.latency_ms, error=row.error
            )
            for row in rows
        ],
        "check_total": db.scalar(select(func.count()).select_from(checks.subquery())),
        "incidents": [
            dict(id=row.id, state=row.state, started_at=row.started_at, resolved_at=row.resolved_at)
            for row in incidents
        ],
    }


@router.put("/monitors/{monitor_id}")
def edit_monitor(monitor_id: str, request_body: dict, user=Depends(require_user), db=Depends(database)):
    from pydantic import ValidationError

    monitor = owned_monitor(db, user, monitor_id, lock=True)
    if monitor.demo or user.preferences.get("demo"):
        raise HTTPException(409, "Real monitor configuration is unavailable in demo mode")
    if request_body.get("kind", monitor.kind) != monitor.kind:
        raise HTTPException(422, "Create a new monitor to change its type")
    existing = json.loads(settings.cipher.decrypt(monitor.secret.encode())) if monitor.secret else {}
    try:
        body = MonitorInput.model_validate(
            {
                **monitor.config,
                **existing,
                "kind": monitor.kind,
                "name": monitor.name,
                "public": monitor.public,
                **request_body,
            }
        )
    except (ValidationError, ValueError):
        raise HTTPException(422, "Invalid monitor configuration") from None
    if monitor.config["notify"] and not body.notify:
        from .m91_lifecycle import close_active_page

        close_active_page(db, monitor)
    configure(monitor, body)
    monitor.lease_token = None
    monitor.next_check = now()
    db.commit()
    return monitor_view(monitor)


@router.delete("/monitors/{monitor_id}", status_code=204)
def delete_monitor(monitor_id: str, user=Depends(require_user), db=Depends(database)):
    from .m91_lifecycle import retire_monitor

    monitor = owned_monitor(db, user, monitor_id, lock=True)
    if monitor.demo or user.preferences.get("demo"):
        raise HTTPException(409, "Real monitor configuration is unavailable in demo mode")
    retire_monitor(db, monitor)
    db.delete(monitor)
    db.commit()


@router.post("/monitors/{monitor_id}/{action}")
def command(
    monitor_id: str,
    action: Literal["pause", "resume", "check", "rotate-heartbeat"],
    user=Depends(require_user),
    db=Depends(database),
):
    limit("monitor_command", user.id, 30, 60)
    monitor = owned_monitor(db, user, monitor_id, lock=True)
    if monitor.demo or user.preferences.get("demo"):
        raise HTTPException(409, "Real monitor commands are unavailable in demo mode")
    timestamp = now()
    if action == "rotate-heartbeat":
        if monitor.kind != "heartbeat":
            raise HTTPException(409, "This monitor is not a heartbeat")
        url = rotate(monitor)
        db.commit()
        return {"heartbeat_url": url}
    if action == "pause":
        from .m91_lifecycle import close_active_page

        close_active_page(db, monitor)
        monitor.paused = True
        monitor.lease_token = None
    elif action == "resume":
        if monitor.paused:
            monitor.paused = False
            if monitor.kind == "heartbeat":
                monitor.heartbeat_at = None
                monitor.created_at = timestamp
            monitor.next_check = timestamp
    else:
        if monitor.paused or monitor.lease_until > timestamp:
            raise HTTPException(409, "Monitor is paused or already running")
        monitor.next_check = timestamp
    db.commit()
    return monitor_view(monitor)


@router.post("/heartbeat/{token}", status_code=204)
def heartbeat(token: str, request: Request, db=Depends(database)):
    limit("heartbeat_ip", client_ip(request), 180, 60)
    if len(token) != 43:
        raise HTTPException(404, "Heartbeat not found")
    hashed = digest(token)
    limit("heartbeat_token", hashed, 30, 60)
    monitor = db.scalar(
        update(Monitor)
        .where(
            Monitor.heartbeat_hash == hashed,
            ~Monitor.demo,
            ~Monitor.paused,
        )
        .values(id=Monitor.id)
        .returning(Monitor)
    )
    if not monitor:
        raise HTTPException(404, "Heartbeat not found")
    timestamp = now()
    if monitor.heartbeat_at is None or timestamp - monitor.heartbeat_at >= 2:
        monitor.heartbeat_count += 1
        monitor.heartbeat_at = timestamp
        record_check(db, monitor, Result(True), timestamp)
        monitor.next_check = timestamp + monitor.config["interval"] + monitor.config["grace"]
    db.commit()
