"""Restricted RSSHub gateway and public-IP-pinned HTTPS egress proxy.

No raw upstream errors, article text, request headers or credentials are logged.
RSSHub is attached only to the internal Docker network; only the proxy has egress.
"""

import hmac
import http.client
import ipaddress
import json
import os
import re
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from lantern.domain.content import is_public_target
from lantern.domain.rsshub_errors import classify_rsshub_failure, extract_rsshub_error_detail
from lantern.domain.social import rsshub_route

ALLOWED_HOSTS = {"t.me", "x.com", "twitter.com", "api.x.com", "api.twitter.com"}
LIMIT = 5 * 1024 * 1024


def public_target(host: str, port: int) -> str:
    if host not in ALLOWED_HOSTS or port != 443:
        raise ValueError("destination_denied")
    answers = {
        str(a[4][0]) for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    }
    if not answers or any(not is_public_target(ipaddress.ip_address(ip)) for ip in answers):
        raise ValueError("destination_denied")
    return min(answers)


def allowed_route(path: str) -> str | None:
    parts = path.split("/")
    if len(parts) != 5:
        return None
    namespace, action, handle = parts[1:4]
    kind = (
        "telegram"
        if (namespace, action) == ("telegram", "channel")
        else "x"
        if (namespace, action) == ("twitter", "user")
        else None
    )
    if kind is None:
        return None
    try:
        return kind if rsshub_route(kind, handle) == path else None
    except ValueError:
        return None


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(12)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def answer(self, status, code):
        body = json.dumps({"code": code}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_CONNECT(self):
        if os.getenv("SOCIAL_MODE") != "proxy":
            self.answer(405, "method_not_allowed")
            return
        target = None
        try:
            match = re.fullmatch(r"([A-Za-z0-9.-]+):443", self.path)
            if not match:
                raise ValueError("destination_denied")
            host = match[1].lower()
            ip = public_target(host, 443)
            target = socket.create_connection((ip, 443), timeout=5)
            self.send_response(200)
            self.end_headers()
            deadline = time.monotonic() + 40
            transferred = 0
            while time.monotonic() < deadline:
                ready, _, _ = select.select(
                    [self.connection, target],
                    [],
                    [],
                    min(1, max(0.01, deadline - time.monotonic())),
                )
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    transferred += len(data)
                    if transferred > LIMIT + 65536:
                        return
                    destination = (
                        target if source is self.connection else self.connection
                    )
                    destination.sendall(data)
        except (ValueError, OSError):
            if target is None:
                self.answer(403, "destination_denied")
        finally:
            if target is not None:
                target.close()

    def do_GET(self):
        if os.getenv("SOCIAL_MODE") == "proxy":
            self.answer(405, "connect_only")
            return
        try:
            key = Path("/run/secrets/gateway_key").read_text().strip()
            if not key or not hmac.compare_digest(
                self.headers.get("Authorization", "").encode(),
                ("Bearer " + key).encode(),
            ):
                self.answer(401, "authentication_required")
                return
            if sum(len(k) + len(v) for k, v in self.headers.items()) > 16384:
                self.answer(431, "headers_too_large")
                return
            if self.path == "/health":
                self.answer(200, "ready")
                return
            kind = allowed_route(self.path)
            if not kind:
                self.answer(403, "route_denied")
                return
            if (
                kind == "x"
                and not Path("/run/secrets/twitter_auth_token").read_text().strip()
            ):
                self.answer(503, "x_auth_required")
                return
            conn = http.client.HTTPConnection("rsshub", 1200, timeout=30)
            try:
                headers = {"Accept-Encoding": "identity"}
                for name in ("If-None-Match", "If-Modified-Since"):
                    if self.headers.get(name):
                        headers[name] = self.headers[name]
                conn.request("GET", self.path, headers=headers)
                reply = conn.getresponse()
                if kind == "x" and reply.status in {401, 403}:
                    self.answer(503, "x_auth_required")
                    return
                if reply.status not in {200, 304, 429}:
                    err_body = reply.read(LIMIT)
                    detail = extract_rsshub_error_detail(err_body)
                    code = classify_rsshub_failure(kind, reply.status, detail)
                    self.answer(502, code)
                    return
                body = bytearray()
                deadline = time.monotonic() + 32
                while reply.status == 200:
                    if time.monotonic() > deadline:
                        raise TimeoutError()
                    chunk = reply.read1(65536)
                    if not chunk:
                        break
                    body.extend(chunk)
                    if len(body) > LIMIT:
                        raise ValueError("response_too_large")
                if reply.status == 200 and "xml" not in reply.getheader(
                    "Content-Type", ""
                ):
                    self.answer(502, "rsshub_invalid_response")
                    return
                self.send_response(reply.status)
                self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                for name in ("ETag", "Last-Modified", "Retry-After"):
                    value = reply.getheader(name)
                    if (
                        value
                        and len(value) < 1024
                        and "\r" not in value
                        and "\n" not in value
                    ):
                        self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)
            finally:
                conn.close()
        except (OSError, ValueError, TimeoutError):
            self.answer(502, "rsshub_upstream_unavailable")


if __name__ == "__main__":
    Server(
        ("0.0.0.0", 3128 if os.getenv("SOCIAL_MODE") == "proxy" else 8000), Handler
    ).serve_forever()
