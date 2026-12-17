import base64
import hashlib
import ipaddress
import logging
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"
    database_url: str = ""
    data_dir: Path | None = None
    app_secret: str = ""
    allowed_origins: str = "http://localhost:5173"
    trusted_hosts: str = ""
    registration_enabled: bool = True
    bootstrap_email: str = ""
    bootstrap_password_hash: SecretStr = SecretStr("")
    bootstrap_monitor_name: str = ""
    bootstrap_monitor_url: str = ""
    private_target_cidrs: str = ""
    allowed_target_ports: str = "80,443"
    max_monitors: int = Field(50, ge=1, le=500)
    min_interval: int = Field(15, ge=5)
    default_interval: int = Field(60, ge=5)
    default_timeout: int = Field(10, ge=1, le=30)
    worker_concurrency: int = Field(4, ge=1, le=32)
    worker_poll: float = Field(1, gt=0, le=30)
    retention_days: int = Field(90, ge=30, le=3650)
    notification_provider: str = "local"
    m91_send_link: SecretStr = SecretStr("")
    m91_channel: str = ""
    m91_owner_email: str = ""
    demo_enabled: bool = True
    log_level: str = "INFO"
    frontend_dist: Path = Path("frontend/dist")
    embedded_worker: bool = False

    @model_validator(mode="after")
    def production_requirements(self):
        persistent_database = (
            f"sqlite:///{(self.data_dir.resolve() / 'uptimeguard.db').as_posix()}" if self.data_dir else None
        )
        if not self.database_url:
            self.database_url = persistent_database or "sqlite:///uptimeguard.db"
        url = urlsplit(self.app_url)
        if (
            not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.path not in {"", "/"}
        ):
            raise ValueError("APP_URL must be an origin")
        if self.default_interval < self.min_interval:
            raise ValueError("DEFAULT_INTERVAL must meet MIN_INTERVAL")
        for cidr in filter(None, (item.strip() for item in self.private_target_cidrs.split(","))):
            ipaddress.ip_network(cidr)
        ports = {int(value.strip()) for value in self.allowed_target_ports.split(",")}
        if not all(1 <= port <= 65535 for port in ports):
            raise ValueError("ALLOWED_TARGET_PORTS must contain valid TCP ports")
        if any("*" in host for host in self.trusted_hosts.split(",")):
            raise ValueError("TRUSTED_HOSTS accepts exact hostnames")
        if self.app_env == "production":
            if len(self.app_secret) < 32 or not self.app_url.startswith("https://"):
                raise ValueError("Production requires a strong APP_SECRET and an HTTPS APP_URL")
            if not self.database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
                if self.database_url != persistent_database:
                    raise ValueError("Production requires PostgreSQL or the persistent DATA_DIR database")
        return self

    @property
    def secure(self):
        return self.app_env == "production"

    @property
    def origins(self):
        return [origin.strip().rstrip("/") for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def hosts(self):
        return [urlsplit(self.app_url).hostname, *filter(None, map(str.strip, self.trusted_hosts.split(",")))]

    @property
    def cipher(self):
        if len(self.app_secret) < 32:
            raise RuntimeError("Generate APP_SECRET with scripts/local_setup.py")
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(self.app_secret.encode()).digest()))


settings = Settings()


def configure_logging():
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
