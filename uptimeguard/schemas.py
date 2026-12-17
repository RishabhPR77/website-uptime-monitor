import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import settings

MonitorKind = Literal["http", "api", "ssl", "keyword", "body", "heartbeat"]
HEADER_NAME = re.compile(r"^[!#$%&'*+.\-^_`|~0-9A-Za-z]+$")
FORBIDDEN_HEADERS = {
    "host",
    "connection",
    "proxy-connection",
    "upgrade",
    "transfer-encoding",
    "content-length",
    "accept-encoding",
    "trailer",
    "te",
    "expect",
    "forwarded",
}


def target_parts(url: str):
    if any(ord(c) <= 32 or ord(c) == 127 or c == "\\" for c in url):
        raise ValueError("Invalid target URL")
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or "%" in parsed.hostname
    ):
        raise ValueError("Use an HTTP(S) URL without user information or a fragment")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in {int(item.strip()) for item in settings.allowed_target_ports.split(",")}:
        raise ValueError("Target port is disabled by the administrator")
    return parsed, port


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=128)


class MonitorInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    kind: MonitorKind = "http"
    url: str | None = Field(default=None, max_length=2048)
    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"] = "GET"
    expected_codes: list[int] = Field(
        default_factory=lambda: list(range(200, 300)), min_length=1, max_length=500
    )
    headers: dict[str, str] | None = Field(default=None, max_length=25)
    body: str | None = Field(default=None, max_length=16384)
    expected_text: str | None = Field(default=None, max_length=16384)
    interval: int = Field(default_factory=lambda: settings.default_interval, ge=5, le=604800)
    timeout: int = Field(default_factory=lambda: settings.default_timeout, ge=1, le=30)
    failure_threshold: int = Field(2, ge=1, le=10)
    recovery_threshold: int = Field(1, ge=1, le=10)
    slow_ms: int | None = Field(default=None, ge=1, le=30000)
    ssl_warning_days: int = Field(14, ge=1, le=90)
    grace: int = Field(60, ge=0, le=86400)
    notify: bool = True
    public: bool = False

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, name):
        if not name.strip():
            raise ValueError("Enter a monitor name")
        return name.strip()

    @model_validator(mode="after")
    def validate_configuration(self):
        if self.interval < settings.min_interval:
            raise ValueError("Interval is below the administrator minimum")
        if self.kind != "heartbeat":
            parsed, _ = target_parts(self.url or "")
            if self.kind == "ssl" and parsed.scheme != "https":
                raise ValueError("SSL monitoring requires HTTPS")
        if self.kind in {"keyword", "body"} and not self.expected_text:
            raise ValueError("Enter expected response text")
        if self.kind in {"keyword", "body"} and self.method == "HEAD":
            raise ValueError("Body verification requires a response body")
        if any(code < 100 or code > 599 for code in self.expected_codes):
            raise ValueError("Expected codes must be between 100 and 599")
        for name, value in (self.headers or {}).items():
            if (
                not HEADER_NAME.fullmatch(name)
                or name.lower() in FORBIDDEN_HEADERS
                or name.lower().startswith(("proxy-", "x-forwarded-"))
                or len(value) > 4096
                or any(ord(char) < 32 or ord(char) > 126 for char in value)
            ):
                raise ValueError("Invalid or restricted header")
        return self


class IncidentAction(BaseModel):
    action: Literal["acknowledge", "investigate", "assign", "note", "resolution_note", "handle", "escalate"]
    note: str = Field("", max_length=4000)
    assignee: str | None = Field(None, max_length=100)


class Preferences(BaseModel):
    name: str = Field("", max_length=100)
    timezone: str = Field("UTC", max_length=100)
    theme: Literal["system", "dark", "light"] = "system"
    default_interval: int = Field(60, ge=5, le=604800)
    failure_threshold: int = Field(2, ge=1, le=10)
    notify: bool = True
    retention_days: int = Field(90, ge=30, le=3650)
    demo: bool = False
