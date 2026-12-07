import json


def test_source_import_roundtrip(admin):
    source = admin.post(
        "/api/v1/sources",
        json={"name": "Import roundtrip", "url": "https://example.org/import-roundtrip"},
    ).json()
    export = admin.post(
        "/api/v1/exports/sources",
        json={"source_ids": [source["id"]]},
    )
    payload = json.loads(export.content)
    payload["sources"][0]["url"] = "https://example.org/import-roundtrip-copy"
    payload["sources"][0]["name"] = "Import roundtrip copy"
    files = {"file": ("sources.json", json.dumps(payload).encode(), "application/json")}
    result = admin.post("/api/v1/imports/sources", files=files)
    assert result.status_code == 200
    body = result.json()
    assert body["sources_created"] == 1
    assert body["sources_updated"] == 0
    urls = {row["url"] for row in admin.get("/api/v1/sources").json()}
    assert "https://example.org/import-roundtrip-copy" in urls


def test_source_import_merge_by_url(admin):
    source = admin.post(
        "/api/v1/sources",
        json={"name": "Merge me", "url": "https://example.org/import-merge"},
    ).json()
    export = admin.post(
        "/api/v1/exports/sources",
        json={"source_ids": [source["id"]]},
    )
    payload = json.loads(export.content)
    payload["sources"][0]["name"] = "Merged name"
    files = {"file": ("sources.json", json.dumps(payload).encode(), "application/json")}
    result = admin.post("/api/v1/imports/sources", files=files)
    assert result.status_code == 200
    assert result.json()["sources_updated"] == 1
    row = next(
        s
        for s in admin.get("/api/v1/sources").json()
        if s["url"] == "https://example.org/import-merge"
    )
    assert row["name"] == "Merged name"


def test_app_import_requires_operator_elevation(admin):
    export = admin.post(
        "/api/v1/exports/app",
        json={"passphrase": "synthetic-export-passphrase"},
    )
    files = {"file": ("backup.lantern", export.content, "application/octet-stream")}
    response = admin.post(
        "/api/v1/imports/app",
        data={"passphrase": "synthetic-export-passphrase", "confirm": "REPLACE"},
        files=files,
    )
    assert response.status_code == 503
    assert response.json()["code"] == "restore_operator_required"


def test_app_import_requires_confirm(admin):
    export = admin.post(
        "/api/v1/exports/app",
        json={"passphrase": "synthetic-export-passphrase"},
    )
    files = {"file": ("backup.lantern", export.content, "application/octet-stream")}
    denied = admin.post(
        "/api/v1/imports/app",
        data={"passphrase": "synthetic-export-passphrase", "confirm": "NOPE"},
        files=files,
    )
    assert denied.status_code == 422
