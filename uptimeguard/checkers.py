import asyncio
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from time import monotonic

import httpx

from .config import settings
from .db import now
from .schemas import target_parts

MAX_BODY = 256 * 1024
TLS = ssl.create_default_context()
METADATA = tuple(map(ipaddress.ip_address, ("169.254.169.254", "100.100.100.200", "fd00:ec2::254")))


@dataclass
class Result:
    ok: bool
    status_code: int | None = None
    latency_ms: int | None = None
    error: str | None = None
    certificate: dict | None = None
    warning: str | None = None


class BlockedTarget(ValueError):
    pass


def safe_address(address, allowed):
    address = ipaddress.ip_address(address)
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        elif address.sixtofour or address.teredo or address in ipaddress.ip_network("64:ff9b::/96"):
            return False
    if address in METADATA or address.is_multicast or address.is_unspecified or address.is_link_local:
        return False
    return address.is_global or any(address in network for network in allowed)


async def resolve(host, port):
    records = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(record[4][0] for record in records))
    allow = [
        ipaddress.ip_network(value.strip())
        for value in settings.private_target_cidrs.split(",")
        if value.strip()
    ]
    if not addresses or any(not safe_address(address, allow) for address in addresses):
        raise BlockedTarget
    return addresses[0]


def certificate_info(certificate, host, warning_days):
    expires = int(ssl.cert_time_to_seconds(certificate["notAfter"]))
    starts = int(ssl.cert_time_to_seconds(certificate["notBefore"]))
    issuer = ", ".join(value for part in certificate["issuer"] for _, value in part)
    days = (expires - now()) // 86400
    return (
        {
            "domain": host,
            "issuer": issuer,
            "expires": expires,
            "valid_from": starts,
            "days": days,
            "valid": True,
        },
        "ssl_expiring" if days < warning_days else None,
    )


async def tls_check(address, port, host, warning_days):
    _, writer = await asyncio.open_connection(address, port, ssl=TLS, server_hostname=host)
    try:
        info, warning = certificate_info(writer.get_extra_info("peercert"), host, warning_days)
        return Result(True, certificate=info, warning=warning)
    finally:
        writer.close()
        await writer.wait_closed()


async def network_check(kind, config, secrets, *, transport=None):
    started = monotonic()

    def milliseconds():
        return round((monotonic() - started) * 1000)

    try:
        async with asyncio.timeout(config["timeout"]):
            target = secrets["url"]
            parsed, port = target_parts(target)
            host = parsed.hostname.encode("idna").decode("ascii")
            address = await resolve(host, port)
            if kind == "ssl":
                result = await tls_check(address, port, host, config["ssl_warning_days"])
                result.latency_ms = milliseconds()
                return result

            url = httpx.URL(target).copy_with(host=address)
            authority = f"[{host}]" if ":" in host else host
            if parsed.port is not None:
                authority += f":{port}"
            headers = dict(secrets.get("headers") or {})
            headers.update({"Host": authority, "Accept-Encoding": "identity"})
            async with (
                httpx.AsyncClient(
                    verify=TLS,
                    trust_env=False,
                    follow_redirects=False,
                    transport=transport,
                    timeout=config["timeout"],
                ) as client,
                client.stream(
                    config["method"],
                    url,
                    headers=headers,
                    content=secrets.get("body"),
                    extensions={"sni_hostname": host},
                ) as response,
            ):
                latency = milliseconds()
                stream = response.extensions.get("network_stream")
                ssl_object = stream.get_extra_info("ssl_object") if stream else None
                certificate, warning = (
                    certificate_info(ssl_object.getpeercert(), host, config["ssl_warning_days"])
                    if ssl_object
                    else (None, None)
                )
                code = response.status_code
                error = None
                if code not in config["expected_codes"]:
                    error = "unexpected_http_status"
                elif kind in {"keyword", "body"}:
                    buffer = bytearray()
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        return Result(
                            False, code, latency, "unsupported_content_encoding", certificate, warning
                        )
                    async for chunk in response.aiter_raw(chunk_size=16384):
                        buffer.extend(chunk)
                        if len(buffer) > MAX_BODY:
                            return Result(False, code, latency, "response_too_large", certificate, warning)
                    text = buffer.decode("utf-8", errors="replace")
                    expected = secrets["expected_text"]
                    if (kind == "keyword" and expected not in text) or (kind == "body" and expected != text):
                        error = "response_text_mismatch"
                if not error and config["slow_ms"] and latency > config["slow_ms"]:
                    error = "slow_response"
                return Result(not error, code, latency, error, certificate, warning)
    except BlockedTarget:
        return Result(False, latency_ms=milliseconds(), error="blocked_destination")
    except (TimeoutError, httpx.TimeoutException):
        return Result(False, latency_ms=milliseconds(), error="request_timeout")
    except (ssl.SSLCertVerificationError, httpx.ConnectError) as exc:
        cause = exc
        while cause:
            if isinstance(cause, ssl.SSLCertVerificationError):
                error = "ssl_expired" if cause.verify_code == 10 else "tls_verification_failed"
                return Result(False, latency_ms=milliseconds(), error=error)
            cause = cause.__cause__
        return Result(False, latency_ms=milliseconds(), error="connection_failed")
    except (httpx.HTTPError, OSError, UnicodeError, ValueError):
        return Result(False, latency_ms=milliseconds(), error="request_failed")


def heartbeat_check(monitor, at):
    last = monitor.heartbeat_at
    expired = (last or monitor.created_at) + monitor.config["interval"] + monitor.config["grace"] <= at
    if expired:
        return Result(False, error="heartbeat_missing")
    if last:
        return Result(True)
    return None
