import logging

from sqlalchemy import exists, or_, select, update
from sqlalchemy.orm import aliased

from .config import settings
from .db import Session, identifier, now
from .models import AlertLink, Incident, Monitor, Notification, User
from .providers import Delivery, provider_named

logger = logging.getLogger(__name__)
TITLES = {
    "monitor.down": "Service unavailable",
    "monitor.recovered": "Service recovered",
    "monitor.slow_response": "Response time threshold exceeded",
    "monitor.ssl_expiring": "Certificate expires soon",
    "monitor.ssl_expired": "Certificate expired",
    "monitor.heartbeat_missing": "Heartbeat missed",
    "incident.created": "Incident opened",
    "incident.acknowledged": "Incident acknowledged",
    "incident.resolved": "Incident resolved",
    "incident.alert_closed": "External alert closed",
}


def provider_for(email, demo=False):
    name = settings.notification_provider
    if demo or (
        name == "m91"
        and (
            not settings.m91_owner_email.strip() or email.lower() != settings.m91_owner_email.strip().lower()
        )
    ):
        return "local"
    return name


def last_m91_event(db, incident):
    return db.scalar(
        select(Notification.event_type)
        .where(Notification.incident_id == incident.id, Notification.provider == "m91")
        .order_by(Notification.enqueue_order.desc())
        .limit(1)
    )


def emit(db, monitor, incident, event_type, severity, *, metadata=None):
    owner = db.get(User, monitor.user_id)
    provider = provider_for(owner.email, monitor.demo)
    close_m91 = (
        incident
        and event_type in {"incident.resolved", "incident.alert_closed"}
        and last_m91_event(db, incident) == "incident.created"
    )
    if close_m91:
        provider = "m91"
    else:
        if not monitor.config["notify"] or event_type == "incident.alert_closed":
            return
        if provider == "m91" and event_type != "incident.created":
            provider = "local"
    event_id = identifier()
    incident_id = incident.id if incident else None
    title = TITLES[event_type]
    event = {
        "id": event_id,
        "incident_id": incident_id,
        "monitor_id": monitor.id,
        "monitor_name": monitor.name,
        "type": event_type,
        "title": title,
        "description": f"{title}. Review monitor history for details.",
        "severity": severity,
        "timestamp": now(),
        "metadata": metadata or {},
        "actions": ["acknowledge", "investigate", "handle", "escalate"]
        if incident and incident.state != "resolved"
        else [],
    }
    db.add(
        Notification(
            id=event_id,
            monitor_id=monitor.id,
            incident_id=incident_id,
            event_type=event_type,
            payload=event,
            provider=provider,
        )
    )


def dispatch_one():
    timestamp = now()
    token = identifier()
    with Session.begin() as db:
        earlier = aliased(Notification)
        pending_predecessor = exists().where(
            or_(
                earlier.incident_id == Notification.incident_id,
                (Notification.provider == "m91") & (earlier.monitor_id == Notification.monitor_id),
            ),
            earlier.provider == Notification.provider,
            earlier.status.in_(("pending", "sending")),
            or_(
                earlier.enqueue_order < Notification.enqueue_order,
                (earlier.enqueue_order == Notification.enqueue_order) & (earlier.id < Notification.id),
            ),
        )
        job_id = db.scalar(
            select(Notification.id)
            .where(
                Notification.status.in_(("pending", "sending")),
                Notification.next_attempt <= timestamp,
                ~pending_predecessor,
            )
            .order_by(Notification.next_attempt, Notification.enqueue_order, Notification.id)
            .limit(1)
        )
        if not job_id:
            return False
        job = db.execute(
            update(Notification)
            .where(
                Notification.id == job_id,
                Notification.status.in_(("pending", "sending")),
                Notification.next_attempt <= timestamp,
            )
            .values(status="sending", lease_token=token, next_attempt=timestamp + 120)
            .returning(Notification)
        ).scalar_one_or_none()
        if not job:
            return False
        link = db.get(AlertLink, (job.incident_id, job.provider)) if job.incident_id else None
        alert_id = link.external_id if link else None
        skip = False
        if job.provider == "m91":
            monitor = db.get(Monitor, job.monitor_id)
            incident = db.get(Incident, job.incident_id)
            if job.event_type == "incident.created":
                superseded = db.scalar(
                    select(
                        exists().where(
                            Notification.incident_id == job.incident_id,
                            Notification.provider == "m91",
                            Notification.enqueue_order > job.enqueue_order,
                        )
                    )
                )
                skip = (
                    not monitor
                    or not incident
                    or incident.active_slot != 1
                    or monitor.paused
                    or not monitor.config["notify"]
                    or superseded
                    or provider_for(db.get(User, monitor.user_id).email, monitor.demo) != "m91"
                )
            else:
                # An old close retried after a later page must leave the current alert alone.
                skip = db.scalar(
                    select(
                        exists().where(
                            Notification.monitor_id == job.monitor_id,
                            Notification.provider == "m91",
                            Notification.event_type == "incident.created",
                            Notification.enqueue_order > job.enqueue_order,
                            Notification.status.in_(("sending", "delivered")),
                        )
                    )
                )

    attempts = job.attempts + 1
    try:
        if skip:
            delivery = None
        else:
            provider = provider_named(job.provider)
            if job.provider == "m91" and job.event_type in {"incident.resolved", "incident.alert_closed"}:
                from .m91 import condition_id

                provider.close(condition_id(job.monitor_id), job.id + ":close")
                delivery = Delivery(job.id)
            else:
                deliver = provider.retry if job.attempts else provider.send
                delivery = deliver(job.payload, job.id, alert_id)
                if job.event_type == "incident.resolved" and (alert_id or delivery.alert_id):
                    provider.close(alert_id or delivery.alert_id, job.id + ":close")
    except Exception as exc:
        logger.warning("Notification delivery failed event=%s attempt=%d", job.id, attempts)
        try:
            error = provider.delivery_error(exc) if "provider" in locals() else "provider_unavailable"
        except Exception:
            error = "provider_delivery_failed"
        if error not in {
            "provider_unavailable",
            "provider_delivery_failed",
            "provider_timeout",
            "provider_rejected",
            "provider_rate_limited",
            "provider_channel_mismatch",
            "provider_no_recipients",
        }:
            error = "provider_delivery_failed"
        values = dict(
            status="failed"
            if attempts >= 6 or error in {"provider_no_recipients", "provider_channel_mismatch"}
            else "pending",
            error=error,
            next_attempt=now() + max(getattr(exc, "retry_after", None) or 0, min(3600, 5 * 2**attempts)),
        )
        delivery = None
    else:
        values = (
            dict(status="delivered", dispatched_at=now(), delivery_id=delivery.id, error=None)
            if delivery
            else dict(status="skipped", error=None)
        )
    with Session.begin() as db:
        updated = db.execute(
            update(Notification)
            .where(
                Notification.id == job.id,
                Notification.lease_token == token,
            )
            .values(**values, attempts=attempts, lease_token=None)
        )
        if updated.rowcount and delivery and delivery.alert_id and job.incident_id and not alert_id:
            db.add(
                AlertLink(incident_id=job.incident_id, provider=job.provider, external_id=delivery.alert_id)
            )
    return True
