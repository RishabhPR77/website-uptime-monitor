from time import time_ns

from sqlalchemy import JSON, BigInteger, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, identifier, now


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(36), unique=True, default=identifier)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)


class LoginSession(Base):
    __tablename__ = "sessions"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf: Mapped[str] = mapped_column(String(64))
    expires: Mapped[int] = mapped_column(Integer, index=True)


class RateBucket(Base):
    __tablename__ = "rate_buckets"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)
    expires: Mapped[int] = mapped_column(Integer, index=True)


class Monitor(Base):
    __tablename__ = "monitors"
    __table_args__ = (Index("ix_monitor_schedule", "paused", "demo", "next_check"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(16))
    config: Mapped[dict] = mapped_column(JSON)
    secret: Mapped[str | None] = mapped_column(Text)
    heartbeat_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    heartbeat_at: Mapped[int | None]
    heartbeat_count: Mapped[int] = mapped_column(default=0)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    public: Mapped[bool] = mapped_column(Boolean, default=False)
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="unknown")
    failures: Mapped[int] = mapped_column(default=0)
    successes: Mapped[int] = mapped_column(default=0)
    first_failure: Mapped[int | None]
    last_success: Mapped[int | None]
    last_failure: Mapped[int | None]
    certificate: Mapped[dict | None] = mapped_column(JSON)
    warning: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[int] = mapped_column(default=now)
    next_check: Mapped[int] = mapped_column(default=now)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[int] = mapped_column(default=0)


class Check(Base):
    __tablename__ = "checks"
    __table_args__ = (Index("ix_check_monitor_time", "monitor_id", "at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    monitor_id: Mapped[str] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"))
    at: Mapped[int] = mapped_column(Integer, index=True)
    ok: Mapped[bool]
    status_code: Mapped[int | None]
    latency_ms: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(String(80))


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (UniqueConstraint("monitor_id", "active_slot"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    monitor_id: Mapped[str] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"), index=True)
    active_slot: Mapped[int | None] = mapped_column(default=1)
    state: Mapped[str] = mapped_column(String(16), default="open")
    severity: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(80))
    started_at: Mapped[int]
    resolved_at: Mapped[int | None]
    recovery_started_at: Mapped[int | None]
    assignee: Mapped[str | None] = mapped_column(String(100))
    acknowledged_at: Mapped[int | None]


class IncidentEntry(Base):
    __tablename__ = "incident_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    at: Mapped[int] = mapped_column(default=now)
    action: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str | None] = mapped_column(String(100))


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notification_dispatch", "status", "next_attempt"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=identifier)
    monitor_id: Mapped[str] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"), index=True)
    incident_id: Mapped[str | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(String(48))
    payload: Mapped[dict] = mapped_column(JSON)
    provider: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[int] = mapped_column(default=now)
    next_attempt: Mapped[int] = mapped_column(default=now)
    enqueue_order: Mapped[int] = mapped_column(BigInteger, default=time_ns)
    dispatched_at: Mapped[int | None]
    acknowledged_at: Mapped[int | None]
    delivery_id: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(String(80))
    lease_token: Mapped[str | None] = mapped_column(String(36))


class AlertLink(Base):
    __tablename__ = "alert_links"
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), primary_key=True)
    external_id: Mapped[str] = mapped_column(String(255))


class M91Retirement(Base):
    __tablename__ = "m91_retirements"
    monitor_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    next_attempt: Mapped[int] = mapped_column(Integer, index=True)
