import http.client
import ipaddress
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import BoundedSemaphore, Timer
from urllib.parse import urljoin, urlsplit

import certifi

from lantern.domain.content import PolicyError, is_public_target, public_url

# CISA consolidated advisory feeds exceed 5 MiB; stay bounded below 8 MiB.
MAX_BYTES = 8 * 1024 * 1024
FEED_CONTENT_TYPES = ("xml", "rss", "atom", "text/plain")
JSON_CONTENT_TYPES = ("json",)
_dns_workers = ThreadPoolExecutor(max_workers=8)
_dns_slots = BoundedSemaphore(8)


def _tls_context() -> ssl.SSLContext:
    # Windows Python often lacks a usable default CA store; certifi matches httpx.
    return ssl.create_default_context(cafile=certifi.where())


@dataclass(frozen=True)
class Response:
    status: int
    body: bytes
    headers: dict[str, str]


def resolve(host: str, port: int) -> list[str]:
    addresses = sorted(
        {str(a[4][0]) for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    )
    if not addresses:
        raise PolicyError("dns_empty")
    for value in addresses:
        addr = ipaddress.ip_address(value)
        if not is_public_target(addr):
            raise PolicyError("unsafe_address")
    return addresses


def remaining(deadline: float) -> float:
    timeout = deadline - time.monotonic()
    if timeout <= 0:
        raise PolicyError("fetch_timeout")
    return timeout


def resolve_before(host: str, port: int, deadline: float) -> list[str]:
    if not _dns_slots.acquire(timeout=remaining(deadline)):
        raise PolicyError("fetch_timeout")
    try:
        result = _dns_workers.submit(resolve, host, port)
    except RuntimeError:
        _dns_slots.release()
        raise
    result.add_done_callback(lambda _: _dns_slots.release())
    try:
        return result.result(timeout=remaining(deadline))
    except TimeoutError:
        result.cancel()
        raise PolicyError("fetch_timeout") from None


def shutdown_wire(wire: socket.socket) -> None:
    try:
        wire.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass  # The connection may already have closed.


def fetch(
    url: str,
    etag: str | None = None,
    modified: str | None = None,
    *,
    allowed_content: tuple[str, ...] = FEED_CONTENT_TYPES,
    extra_headers: dict[str, str] | None = None,
) -> Response:
    deadline = time.monotonic() + 30
    headers = {"User-Agent": "Lantern/0.1 (+self-hosted reader)", "Accept-Encoding": "identity"}
    if extra_headers:
        headers.update(extra_headers)
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified
    for _ in range(4):
        url = public_url(url)
        p = urlsplit(url)
        host = p.hostname or ""
        port = p.port or (443 if p.scheme == "https" else 80)
        addresses = resolve_before(host, port, deadline)
        # Connect to the validated numeric address. TLS still verifies the original hostname.
        raw = socket.create_connection((addresses[0], port), timeout=min(5, remaining(deadline)))
        conn = http.client.HTTPConnection(host, port, timeout=15)
        timer = None
        reply = None
        try:
            wire = (
                _tls_context().wrap_socket(raw, server_hostname=host, do_handshake_on_connect=False)
                if p.scheme == "https"
                else raw
            )
            conn.sock = wire
            timer = Timer(remaining(deadline), shutdown_wire, args=(wire,))
            timer.daemon = True
            timer.start()
            wire.settimeout(min(15, remaining(deadline)))
            if isinstance(wire, ssl.SSLSocket):
                wire.do_handshake()
            path = p.path or "/"
            if p.query:
                path += "?" + p.query
            try:
                conn.request("GET", path, headers=headers)
                reply = conn.getresponse()
            except http.client.HTTPException as exc:
                remaining(deadline)
                raise PolicyError("upstream_malformed_response") from exc
            remaining(deadline)
            response_headers = {k.lower(): v for k, v in reply.getheaders()}
            if reply.status in {301, 302, 303, 307, 308}:
                location = response_headers.get("location")
                if not location:
                    raise PolicyError("redirect_missing")
                url = urljoin(url, location)
                headers.pop("If-None-Match", None)
                headers.pop("If-Modified-Since", None)
                continue
            if reply.status != 200:
                return Response(reply.status, b"", response_headers)
            if response_headers.get("content-encoding", "identity") not in {"", "identity"}:
                raise PolicyError("compressed_response_disabled")
            if int(response_headers.get("content-length", "0")) > MAX_BYTES:
                raise PolicyError("response_too_large")
            chunks: list[bytes] = []
            size = 0
            while True:
                if time.monotonic() >= deadline:
                    raise PolicyError("fetch_timeout")
                wire.settimeout(min(5, remaining(deadline)))
                try:
                    chunk = reply.read1(min(65536, MAX_BYTES + 1 - size))
                except http.client.HTTPException as exc:
                    remaining(deadline)
                    raise PolicyError("upstream_malformed_response") from exc
                remaining(deadline)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise PolicyError("response_too_large")
                chunks.append(chunk)
            payload = b"".join(chunks)
            ctype = response_headers.get("content-type", "").lower()
            if ctype and not any(token in ctype for token in allowed_content):
                # Some government CDNs label JSON as generic binary or HTML.
                if not payload.lstrip().startswith((b"{", b"[")):
                    raise PolicyError("unexpected_content_type")
            return Response(200, payload, response_headers)
        finally:
            if timer is not None:
                timer.cancel()
            if reply is not None:
                reply.close()
            conn.close()
            raw.close()
    raise PolicyError("too_many_redirects")


def fetch_json(url: str) -> Response:
    """HTTPS JSON APIs (e.g. NVD); feed content-type rules stay on fetch()."""
    return fetch(
        url,
        allowed_content=JSON_CONTENT_TYPES,
        extra_headers={"Accept": "application/json"},
    )
