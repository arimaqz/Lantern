import json

from lantern.services.exports import SOURCE_CONFIG_KEYS, resolve_source_ids


def test_resolve_source_ids_by_group_and_entry(admin):
    rss = admin.post(
        "/api/v1/sources", json={"name": "Export RSS", "url": "https://example.org/export-rss"}
    ).json()
    admin.post(
        "/api/v1/sources",
        json={
            "name": "Export Telegram",
            "url": "https://example.org/export-tg",
            "adapter_type": "telegram",
        },
    )
    rows = admin.get("/api/v1/sources").json()
    chosen = resolve_source_ids(["rss"], [rss["id"]], rows)
    assert rss["id"] in chosen
    assert all(
        next(r for r in rows if r["id"] == identity)["adapter_type"] == "rss" for identity in chosen
    )


def test_source_export_configuration_only(admin):
    source = admin.post(
        "/api/v1/sources",
        json={"name": "Config export", "url": "https://example.org/config-export"},
    ).json()
    json_response = admin.post(
        "/api/v1/exports/sources",
        json={"source_ids": [source["id"]]},
    )
    assert json_response.status_code == 200
    payload = json.loads(json_response.content)
    assert payload["scope"] == "configuration"
    assert set(payload["sources"][0]) == set(SOURCE_CONFIG_KEYS)
    assert "entries" not in payload
    assert "items" not in payload


def test_app_export_download(admin):
    admin.post(
        "/api/v1/sources", json={"name": "App export", "url": "https://example.org/app-export"}
    )
    response = admin.post(
        "/api/v1/exports/app",
        json={"passphrase": "synthetic-export-passphrase"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/octet-stream")
    assert response.content.startswith(b"SIGNALBK1")
    assert b"testadmin" not in response.content


def test_export_validation(admin):
    assert admin.post("/api/v1/exports/sources", json={}).status_code == 422
    assert admin.post("/api/v1/exports/app", json={"passphrase": "short"}).status_code == 422
