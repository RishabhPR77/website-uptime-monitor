from sqlalchemy import and_, case, func, select

from .db import now
from .models import Check, Incident

RANGES = {"24h": (86400, 3600), "7d": (7 * 86400, 6 * 3600), "30d": (30 * 86400, 86400)}


def metrics(db, monitor_ids, period):
    span, step = RANGES[period]
    end = now()
    start = end - span
    bucket = ((Check.at - start) // step).label("bucket")
    rows = db.execute(
        select(
            Check.monitor_id,
            bucket,
            func.count().label("total"),
            func.sum(case((Check.ok.is_(True), 1), else_=0)).label("up"),
            func.sum(Check.latency_ms).label("latency_sum"),
            func.count(Check.latency_ms).label("latency_count"),
        )
        .where(Check.monitor_id.in_(monitor_ids), Check.at >= start, Check.at <= end)
        .group_by(Check.monitor_id, bucket)
    ).all()

    def empty():
        return [
            dict(at=start + index * step, total=0, up=0, latency_sum=0, latency_count=0)
            for index in range(span // step)
        ]

    total = empty()
    timelines = {monitor_id: empty() for monitor_id in monitor_ids}
    for row in rows:
        index = min(row.bucket, len(total) - 1)
        for item in (total[index], timelines[row.monitor_id][index]):
            item["total"] += row.total
            item["up"] += row.up
            item["latency_sum"] += row.latency_sum or 0
            item["latency_count"] += row.latency_count

    def format_series(series):
        return [
            dict(
                at=item["at"],
                uptime=percentage(item["up"], item["total"]),
                checks=item["total"],
                latency_ms=average(item["latency_sum"], item["latency_count"]),
            )
            for item in series
        ]

    return {
        "uptime": percentage(sum(item["up"] for item in total), sum(item["total"] for item in total)),
        "latency_ms": average(
            sum(item["latency_sum"] for item in total), sum(item["latency_count"] for item in total)
        ),
        "series": format_series(total),
        "timelines": {key: format_series(value) for key, value in timelines.items()},
    }


def percentage(up, total):
    return round(up * 100 / total, 2) if total else None


def average(value, count):
    return round(value / count) if count else None


def overlaps(period):
    cutoff = now() - RANGES[period][0]
    return and_(
        Incident.started_at <= now(), (Incident.resolved_at.is_(None) | (Incident.resolved_at >= cutoff))
    )
