import http.server
import socket
import threading
from unittest.mock import patch

import pytest

from lantern.domain.content import PolicyError
from lantern.ingestion.fetch import MAX_BYTES, fetch, fetch_json


@pytest.fixture
def server():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1/private")
            elif self.path == "/large":
                self.send_response(200)
                self.send_header("Content-Length", str(MAX_BYTES + 1))
            elif self.path == "/compressed":
                self.send_response(200)
                self.send_header("Content-Encoding", "gzip")
            elif self.path == "/json":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            else:
                self.send_response(200)
                self.send_header("Content-Type", "application/rss+xml")
            self.end_headers()
            if self.path == "/feed":
                self.wfile.write(b"<rss><channel/></rss>")

        def log_message(self, *_):
            pass

    service = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=service.serve_forever, daemon=True)
    thread.start()
    yield service.server_address
    service.shutdown()
    service.server_close()


def test_connection_is_pinned_and_host_preserved(server):
    real_connect = socket.create_connection
    observed = []

    def connect(address, timeout):
        observed.append(address)
        return real_connect(server, timeout=timeout)

    with (
        patch("lantern.ingestion.fetch.resolve", return_value=["8.8.8.8"]) as resolver,
        patch("socket.create_connection", side_effect=connect),
    ):
        response = fetch("http://example.org/feed")
        assert response.body == b"<rss><channel/></rss>"
        assert observed == [("8.8.8.8", 80)]
        resolver.assert_called_once_with("example.org", 80)


def test_fetch_json_allows_json_content_type(server):
    real_connect = socket.create_connection
    with (
        patch("lantern.ingestion.fetch.resolve", return_value=["8.8.8.8"]),
        patch(
            "socket.create_connection",
            side_effect=lambda address, timeout: real_connect(server, timeout=timeout),
        ),
    ):
        assert fetch_json("http://example.org/json").body == b""
        with pytest.raises(PolicyError, match="unexpected_content_type"):
            fetch("http://example.org/json")


@pytest.mark.parametrize(
    "path,code",
    [
        ("redirect", "unsafe_address"),
        ("large", "response_too_large"),
        ("compressed", "compressed_response_disabled"),
    ],
)
def test_redirect_and_payload_policies(server, path, code):
    real_connect = socket.create_connection
    with (
        patch("lantern.ingestion.fetch.resolve", return_value=["8.8.8.8"]),
        patch(
            "socket.create_connection",
            side_effect=lambda address, timeout: real_connect(server, timeout=timeout),
        ),
    ):
        with pytest.raises(PolicyError, match=code):
            fetch("http://example.org/" + path)
