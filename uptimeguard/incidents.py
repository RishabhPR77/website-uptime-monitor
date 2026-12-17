from sqlalchemy import select

from .db import identifier
from .models import Check, Incident, IncidentEntry, User
from .notifications import emit, last_m91_event, provider_for

SPECIAL = {
    "slow_response": "monitor.slow_response",
    "ssl_expired": "monitor.ssl_expired",
    "heartbeat_missing": "monitor.heartbeat_missing",
}


def record_check(db, monitor, result, at):
    db.add(
        Check(
            monitor_id=monitor.id,
            at=at,
            ok=result.ok,
            status_code=result.status_code,
            latency_ms=result.latency_ms,
            error=result.error,
        )
    )
    if result.certificate:
        monitor.certificate = result.certificate
    elif result.error in {"ssl_expired", "tls_verification_failed"}:
        previous = monitor.certificate or {}
        monitor.certificate = {**previous, "valid": False}
    if result.warning and result.warning != monitor.warning:
        emit(
            db,
            monitor,
            None,
            "monitor.ssl_expiring",
            "warning",
            metadata={"days_remaining": result.certificate["days"]},
        )
    if result.certificate or result.ok or result.error in {"ssl_expired", "tls_verification_failed"}:
        monitor.warning = result.warning
    active = db.scalar(select(Incident).where(Incident.monitor_id == monitor.id, Incident.active_slot == 1))
    if result.ok:
        monitor.last_success = at
        monitor.successes += 1
        monitor.failures = 0
        monitor.first_failure = None
        if active and active.recovery_started_at is None:
            active.recovery_started_at = at
        if active and monitor.successes >= monitor.config["recovery_threshold"]:
            active.state = "resolved"
            active.active_slot = None
            active.resolved_at = at
            metadata = {"downtime_seconds": active.recovery_started_at - active.started_at}
            entry(db, active, "resolved", "Automatic recovery confirmed.")
            emit(db, monitor, active, "monitor.recovered", "info", metadata=metadata)
            emit(db, monitor, active, "incident.resolved", "info", metadata=metadata)
        if not active or active.state == "resolved":
            monitor.status = "healthy"
    else:
        monitor.last_failure = at
        monitor.successes = 0
        monitor.failures += 1
        if active:
            active.recovery_started_at = None
            if (
                not monitor.demo
                and monitor.config["notify"]
                and provider_for(db.get(User, monitor.user_id).email) == "m91"
                and last_m91_event(db, active) == "incident.alert_closed"
            ):
                emit(
                    db,
                    monitor,
                    active,
                    "incident.created",
                    active.severity,
                    metadata={"reason": active.reason},
                )
        if monitor.first_failure is None:
            monitor.first_failure = at
        if monitor.failures >= monitor.config["failure_threshold"]:
            monitor.status = "down"
            if not active:
                reason = result.error or "check_failed"
                severity = "warning" if reason == "slow_response" else "critical"
                active = Incident(
                    id=identifier(),
                    monitor_id=monitor.id,
                    state="open",
                    severity=severity,
                    reason=reason,
                    started_at=monitor.first_failure,
                )
                db.add(active)
                entry(db, active, "opened")
                emit(db, monitor, active, "monitor.down", severity)
                if reason in SPECIAL:
                    emit(db, monitor, active, SPECIAL[reason], severity)
                emit(db, monitor, active, "incident.created", severity, metadata={"reason": reason})
        elif monitor.status != "down":
            monitor.status = "degraded"


def entry(db, incident, action, note="", actor=None):
    db.add(IncidentEntry(incident_id=incident.id, action=action, note=note, actor=actor))
