import asyncio
import logging
import signal

from sqlalchemy import delete, select, update

from .checkers import heartbeat_check, network_check
from .config import configure_logging, settings
from .db import Session, identifier, now
from .incidents import record_check
from .m91_lifecycle import sync_m91
from .models import Check, Incident, LoginSession, Monitor, Notification, RateBucket, User
from .notifications import dispatch_one, provider_named

logger = logging.getLogger(__name__)


def claim():
    timestamp = now()
    with Session.begin() as db:
        eligible = (
            Monitor.demo.is_(False),
            Monitor.paused.is_(False),
            Monitor.next_check <= timestamp,
            Monitor.lease_until <= timestamp,
        )
        monitor_id = db.scalar(select(Monitor.id).where(*eligible).order_by(Monitor.next_check).limit(1))
        if monitor_id:
            return db.execute(
                update(Monitor)
                .where(Monitor.id == monitor_id, *eligible)
                .values(
                    lease_token=identifier(),
                    lease_until=timestamp + 90,
                )
                .returning(Monitor)
            ).scalar_one_or_none()
    return None


async def run_check(monitor):
    result = None
    if monitor.kind != "heartbeat":
        from json import loads

        secret = loads(settings.cipher.decrypt(monitor.secret.encode()))
        result = await network_check(monitor.kind, monitor.config, secret)
    timestamp = now()
    with Session.begin() as db:
        current = db.execute(
            update(Monitor)
            .where(
                Monitor.id == monitor.id,
                Monitor.lease_token == monitor.lease_token,
                Monitor.paused.is_(False),
            )
            .values(lease_token=None, lease_until=0, next_check=timestamp + monitor.config["interval"])
            .returning(Monitor)
        ).scalar_one_or_none()
        if not current:
            return
        if current.kind == "heartbeat":
            result = heartbeat_check(current, timestamp)
            current.next_check = timestamp + min(60, current.config["interval"])
            if result and result.ok:
                # Recovery thresholds count distinct pings, never repeated observation of one ping.
                db.add(Check(monitor_id=current.id, at=timestamp, ok=True))
                return
        if result:
            record_check(db, current, result, timestamp)


def cleanup():
    timestamp = now()
    with Session.begin() as db:
        db.execute(delete(LoginSession).where(LoginSession.expires <= timestamp))
        db.execute(delete(RateBucket).where(RateBucket.expires <= timestamp))
        users = db.execute(select(User.id, User.preferences)).all()
        for user_id, prefs in users:
            days = min(settings.retention_days, prefs.get("retention_days", settings.retention_days))
            cutoff = timestamp - days * 86400
            monitors = select(Monitor.id).where(Monitor.user_id == user_id)
            db.execute(delete(Check).where(Check.monitor_id.in_(monitors), Check.at < cutoff))
            db.execute(
                delete(Notification).where(
                    Notification.monitor_id.in_(monitors),
                    Notification.created_at < cutoff,
                    Notification.status.in_(("delivered", "failed", "skipped")),
                    ~(
                        (Notification.provider == "m91")
                        & Notification.incident_id.in_(select(Incident.id).where(Incident.active_slot == 1))
                    ),
                )
            )


async def wait_period(stop):
    try:
        await asyncio.wait_for(stop.wait(), timeout=settings.worker_poll)
    except TimeoutError:
        pass


async def monitor_loop(stop):
    while not stop.is_set():
        try:
            monitor = claim()
            if monitor:
                await run_check(monitor)
                continue
        except Exception:
            logger.error("Monitoring cycle failed")
        await wait_period(stop)


async def notification_loop(stop):
    last_cleanup = 0
    while not stop.is_set():
        try:
            if now() - last_cleanup >= 3600:
                await asyncio.to_thread(cleanup)
                last_cleanup = now()
            if await asyncio.to_thread(dispatch_one):
                continue
        except Exception:
            logger.error("Notification or retention cycle failed")
        await wait_period(stop)


async def run_worker(stop):
    configure_logging()
    _ = settings.cipher
    provider_named(settings.notification_provider)
    logger.info("Monitoring worker started concurrency=%d", settings.worker_concurrency)
    await asyncio.gather(
        notification_loop(stop),
        m91_loop(stop),
        *(monitor_loop(stop) for _ in range(settings.worker_concurrency)),
    )


async def m91_loop(stop):
    while not stop.is_set():
        try:
            await asyncio.to_thread(sync_m91)
        except Exception:
            logger.warning("M91 synchronization deferred")
        try:
            await asyncio.wait_for(stop.wait(), timeout=15)
        except TimeoutError:
            pass


async def main():
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    try:
        loop.add_signal_handler(signal.SIGTERM, stop.set)
    except NotImplementedError:
        signal.signal(signal.SIGTERM, lambda *_: loop.call_soon_threadsafe(stop.set))
    await run_worker(stop)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
