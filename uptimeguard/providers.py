from abc import ABC, abstractmethod
from dataclasses import dataclass
from importlib.metadata import entry_points


@dataclass(frozen=True)
class Delivery:
    id: str
    alert_id: str | None = None


class NotificationProvider(ABC):
    @abstractmethod
    def send(self, event: dict, idempotency_key: str, alert_id: str | None) -> Delivery: ...

    @abstractmethod
    def status(self, alert_id: str) -> str: ...

    @abstractmethod
    def responses(self, alert_id: str, cursor: str | None) -> tuple[list[dict], str | None]: ...

    @abstractmethod
    def close(self, alert_id: str, idempotency_key: str) -> None: ...

    @abstractmethod
    def test(self) -> bool: ...

    def delivery_error(self, exc: Exception) -> str:
        return "provider_delivery_failed"

    def retry(self, event: dict, idempotency_key: str, alert_id: str | None) -> Delivery:
        return self.send(event, idempotency_key, alert_id)


class LocalNotificationProvider(NotificationProvider):
    def send(self, event, idempotency_key, alert_id):
        return Delivery(idempotency_key)

    def status(self, alert_id):
        return "delivered"

    def responses(self, alert_id, cursor):
        return [], cursor

    def close(self, alert_id, idempotency_key):
        pass

    def test(self):
        return True


def provider_named(name):
    if name == "local":
        return LocalNotificationProvider()
    if name == "m91":
        from .m91 import M91NotificationProvider

        return M91NotificationProvider()
    matches = entry_points(group="uptimeguard.notification_providers", name=name)
    if len(matches) != 1:
        raise LookupError("Configured notification provider is unavailable")
    provider = next(iter(matches)).load()()
    if not isinstance(provider, NotificationProvider):
        raise TypeError("Invalid notification provider")
    return provider
