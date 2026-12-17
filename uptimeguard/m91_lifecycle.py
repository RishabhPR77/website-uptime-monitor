import logging

from sqlalchemy import delete, exists, select, update

from .config import settings
from .db import Session, now
from .incidents import entry
from .m91 import M91Error, condition_id
from .models import AlertLink, Incident, IncidentEntry, M91Retirement, Monitor, Notification, User
from .notifications import emit, last_m91_event, provider_for
from .providers import provider_named

logger = logging.getLogger(__name__)


def close_active_page(db, monitor):
    if monitor.demo:
        return
    incident = db.scalar(select(Incident).where(Incident.monitor_id == monitor.id, Incident.active_slot == 1))
    if incident:
        emit(db, monitor, incident, "incident.alert_closed", "info")


def retire_monitor(db, monitor):
    if monitor.demo:
        return
    job = db.scalars(
        select(Notification)
        .where(Notification.monitor_id == monitor.id, Notification.provider == "m91")
        .order_by(Notification.enqueue_order.desc())
        .limit(1)
    ).first()
    has_link = db.scalar(
        select(
            exists().where(
                AlertLink.provider == "m91",
                AlertLink.incident_id.in_(select(Incident.id).where(Incident.monitor_id == monitor.id)),
            )
        )
    )
    if job or has_link:
        # A create request already in flight can finish after the monitor is deleted.
        # Wait for the outbox's dispatch lease before sending the final close.
        db.add(M91Retirement(monitor_id=monitor.id, next_attempt=now() + 120))


def retire_due_page(provider):
    timestamp = now()
    with Session.begin() as db:
        monitor_id = db.scalar(
            select(M91Retirement.monitor_id)
            .where(M91Retirement.next_attempt <= timestamp)
            .order_by(M91Retirement.next_attempt)
            .limit(1)
        )
        if not monitor_id:
            return
        claimed = db.execute(
            update(M91Retirement)
            .where(M91Retirement.monitor_id == monitor_id, M91Retirement.next_attempt <= timestamp)
            .values(next_attempt=timestamp + 120)
        )
        if not claimed.rowcount:
            return
    provider.close(condition_id(monitor_id), "retire:" + monitor_id)
    with Session.begin() as db:
        db.execute(delete(M91Retirement).where(M91Retirement.monitor_id == monitor_id))


def apply_responses(incident_id, monitor_id, responses):
    if not responses:
        return
    with Session.begin() as db:
        monitor = db.scalar(
            update(Monitor)
            .where(
                Monitor.id == monitor_id,
                ~Monitor.paused,
                ~Monitor.demo,
            )
            .values(id=Monitor.id)
            .returning(Monitor)
        )
        incident = db.get(Incident, incident_id)
        if not monitor or not incident or incident.active_slot != 1 or not monitor.config["notify"]:
            return
        if provider_for(db.get(User, monitor.user_id).email) != "m91":
            return
        if last_m91_event(db, incident) != "incident.created":
            return
        actions = set(
            db.scalars(select(IncidentEntry.action).where(IncidentEntry.incident_id == incident_id))
        )
        if any(response["action"] == "seen" for response in responses) and "m91_seen" not in actions:
            entry(db, incident, "m91_seen", "A SupportPilot member marked the alert as seen.", "M91")
        if any(response["action"] == "handle" for response in responses) and "m91_claimed" not in actions:
            if not incident.acknowledged_at:
                incident.acknowledged_at = now()
                emit(db, monitor, incident, "incident.acknowledged", "info")
            incident.state = "investigating"
            incident.assignee = incident.assignee or "M91 responder"
            entry(db, incident, "m91_claimed", "A SupportPilot member took ownership in M91.", "M91")


def sync_m91():
    if not settings.m91_send_link.get_secret_value():
        return
    provider = provider_named("m91")
    try:
        retire_due_page(provider)
    except M91Error as exc:
        logger.warning("M91 retirement deferred code=%s", exc.code)
    if settings.notification_provider != "m91" or not settings.m91_owner_email.strip():
        return
    with Session() as db:
        active = db.execute(
            select(Incident.id, Monitor.id, AlertLink.external_id)
            .select_from(AlertLink)
            .join(Incident)
            .join(Monitor)
            .join(User)
            .where(
                AlertLink.provider == "m91",
                Incident.active_slot == 1,
                ~Monitor.demo,
                ~Monitor.paused,
                User.email == settings.m91_owner_email.strip().lower(),
                ~exists().where(
                    IncidentEntry.incident_id == Incident.id, IncidentEntry.action == "m91_claimed"
                ),
            )
            .order_by(Incident.started_at)
        ).all()
    for incident_id, monitor_id, alert_id in active:
        try:
            responses, _ = provider.responses(alert_id, None)
            apply_responses(incident_id, monitor_id, responses)
        except M91Error as exc:
            logger.warning("M91 response check deferred code=%s", exc.code)
            if exc.code in {"provider_timeout", "provider_delivery_failed", "provider_rate_limited"}:
                break
