"""Verify login and multipart source import on an isolated CI Compose stack."""

import http.cookiejar
import json
import urllib.request
from pathlib import Path

origin = "http://127.0.0.1:8080"
secret_dir = Path(__file__).resolve().parents[1] / "deploy" / "secrets"
password = (secret_dir / "admin_password").read_text(encoding="utf-8").strip()
client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def post(path, data, content_type, csrf=None):
    headers = {"Origin": origin, "Content-Type": content_type}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    request = urllib.request.Request(origin + "/api/v1" + path, data=data, headers=headers)
    with client.open(request, timeout=15) as response:
        return json.load(response)


login = post(
    "/auth/login",
    json.dumps({"username": "admin", "password": password}).encode(),
    "application/json",
)
bundle = json.dumps(
    {
        "format": 1,
        "kind": "sources",
        "sources": [
            {
                "name": "Compose smoke fixture",
                "url": "https://example.org/compose-smoke.xml",
                "adapter_type": "rss",
                "enabled": False,
                "interval_seconds": 900,
            }
        ],
    }
).encode()
body = (
    b'--fixture\r\nContent-Disposition: form-data; name="file"; filename="sources.json"\r\n'
    b"Content-Type: application/json\r\n\r\n" + bundle + b"\r\n--fixture--\r\n"
)
result = post("/imports/sources", body, "multipart/form-data; boundary=fixture", login["csrf_token"])
if result["sources_created"] + result["sources_updated"] != 1:
    raise SystemExit("Compose source import did not persist its fixture")
print("Compose sign-in and source import passed.")
