import math

from sqlalchemy import select

from .checkers import Result
from .db import now
from .incidents import record_check
from .models import Check, Monitor

EXAMPLES = (
    ("Main Website", "http", "www.example.test", 118),
    ("Production API", "api", "api.example.test", 184),
    ("Payment Gateway", "api", "pay.example.test", 271),
    ("Authentication Service", "keyword", "auth.example.test", 147),
    ("Database Backup", "heartbeat", None, None),
    ("SSL Certificate", "ssl", "www.example.test", 93),
)

SCENARIOS = {
    "down": Result(False, error="connection_failed"),
    "http_500": Result(False, 500, 185, "unexpected_http_status"),
    "slow": Result(False, 200, 2640, "slow_response"),
    "ssl_expired": Result(False, error="ssl_expired"),
    "heartbeat_missed": Result(False, error="heartbeat_missing"),
    "recover": Result(True, 200, 126),
}


def seed(db, user_id):
    if db.scalar(select(Monitor.id).where(Monitor.user_id == user_id, Monitor.demo).limit(1)):
        return
    timestamp = now()
    hour = timestamp - timestamp % 3600
    for index, (name, kind, host, latency) in enumerate(EXAMPLES):
        monitor = Monitor(
            user_id=user_id,
            name=name,
            kind=kind,
            demo=True,
            public=False,
            created_at=timestamp - 30 * 86400,
            status="healthy",
            last_success=timestamp - 120,
            config=dict(
                target_host=host,
                method="GET",
                expected_codes=[200],
                interval=60,
                timeout=10,
                failure_threshold=2,
                recovery_threshold=1,
                ssl_warning_days=14,
                grace=60,
                notify=True,
                slow_ms=1000,
            ),
        )
        db.add(monitor)
        db.flush()
        for sample in range(120):
            if kind == "heartbeat" and sample % 6:
                continue
            variation = round(25 * math.sin(sample / 5 + index) + (sample * 7 + index) % 27)
            db.add(
                Check(
                    monitor_id=monitor.id,
                    at=hour - (120 - sample) * 720,
                    ok=True,
                    latency_ms=latency + variation if latency else None,
                    status_code=200 if kind not in {"heartbeat", "ssl"} else None,
                )
            )
        if name == "Production API":
            for offset in (2400, 2100):
                record_check(
                    db, monitor, Result(False, 503, 310, "unexpected_http_status"), timestamp - offset
                )
        if kind == "ssl":
            record_check(
                db,
                monitor,
                Result(
                    True,
                    latency_ms=93,
                    warning="ssl_expiring",
                    certificate={
                        "domain": host,
                        "issuer": "UptimeGuard Demo CA",
                        "valid": True,
                        "valid_from": timestamp - 68 * 86400,
                        "expires": timestamp + 11 * 86400,
                        "days": 11,
                    },
                ),
                timestamp - 120,
            )
        if kind == "heartbeat":
            monitor.heartbeat_at = timestamp - 120
