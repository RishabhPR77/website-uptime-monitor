from argon2 import Type, extract_parameters
from argon2.exceptions import InvalidHashError
from sqlalchemy import select

from .config import settings
from .db import Session
from .models import Monitor, User
from .monitors import configure
from .schemas import MonitorInput


def provision():
    email = settings.bootstrap_email.strip().lower()
    password_hash = settings.bootstrap_password_hash.get_secret_value()
    if not email and not password_hash:
        return
    try:
        valid_hash = extract_parameters(password_hash).type == Type.ID
    except (InvalidHashError, ValueError):
        valid_hash = False
    if not email or not valid_hash:
        raise RuntimeError("Bootstrap requires an email and a valid Argon2id password hash")

    with Session.begin() as db:
        if db.scalar(select(User.id).where(User.email == email)):
            return
        user = User(email=email, password=password_hash, preferences={"demo": False})
        db.add(user)
        db.flush()
        if settings.bootstrap_monitor_url:
            config = MonitorInput(
                name=settings.bootstrap_monitor_name or "Website",
                url=settings.bootstrap_monitor_url,
                expected_codes=[200],
                interval=max(120, settings.min_interval),
                timeout=30,
                notify=False,
            )
            monitor = Monitor(user_id=user.id)
            configure(monitor, config)
            db.add(monitor)
