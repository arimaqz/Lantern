import sqlalchemy as sa

from lantern.db import engine
from lantern.db.schema import user_profiles, users


def test_reader_cannot_manage_users(admin):
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
        },
    )
    assert created.status_code == 201, created.text
    login = admin.post(
        "/api/v1/auth/login",
        json={"username": "reader", "password": "synthetic-test-password-only"},
    )
    admin.headers["x-csrf-token"] = login.json()["csrf_token"]
    assert admin.get("/api/v1/users").status_code == 403
    assert (
        admin.post(
            "/api/v1/users",
            json={
                "username": "another",
                "password": "synthetic-test-password-only",
                "role": "reader",
            },
        ).status_code
        == 403
    )


def test_profiles_stay_separate(admin):
    first = admin.get("/api/v1/auth/me").json()
    second = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
            "timezone": "Asia/Tehran",
            "theme": "light",
        },
    )
    assert second.status_code == 422
    second = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
            "timezone": "Asia/Tehran",
        },
    ).json()
    assert second["profile"]["display_name"] == "Reader"
    assert second["profile"]["timezone"] == "Asia/Tehran"
    assert second["profile"]["theme"] == "dark"
    assert first["profile"]["theme"] == "dark"
    assert first["profile"]["timezone"] == "UTC"
    changed = admin.patch(
        "/api/v1/users/" + second["id"],
        json={"timezone": "Europe/Berlin", "display_name": "Reader two"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["profile"]["timezone"] == "Europe/Berlin"
    assert changed.json()["profile"]["theme"] == "dark"
    forced = admin.patch("/api/v1/users/" + second["id"], json={"theme": "obsidian"})
    assert forced.status_code == 200, forced.text
    assert forced.json()["profile"]["theme"] == "dark"
    assert admin.get("/api/v1/auth/me").json()["profile"]["timezone"] == "UTC"
    login = admin.post(
        "/api/v1/auth/login",
        json={"username": "reader", "password": "synthetic-test-password-only"},
    )
    admin.headers["x-csrf-token"] = login.json()["csrf_token"]
    own = admin.patch("/api/v1/auth/profile", json={"density": "compact", "theme": "parchment"})
    assert own.json()["profile"]["density"] == "compact"
    assert own.json()["profile"]["theme"] == "parchment"
    assert own.json()["profile"]["timezone"] == "Europe/Berlin"
    with engine().begin() as db:
        admin_id = db.scalar(sa.select(users.c.id).where(users.c.username == "testadmin"))
        admin_density = db.scalar(
            sa.select(user_profiles.c.density).where(user_profiles.c.user_id == admin_id)
        )
    assert admin_density == "comfortable"


def test_admin_cannot_remove_self_or_last_admin(admin):
    me = admin.get("/api/v1/auth/me").json()
    assert admin.delete("/api/v1/users/" + me["id"]).status_code == 409
    assert admin.patch("/api/v1/users/" + me["id"], json={"role": "reader"}).status_code == 409
    created = admin.post(
        "/api/v1/users",
        json={
            "username": "reader",
            "password": "synthetic-test-password-only",
            "role": "reader",
            "display_name": "Reader",
        },
    ).json()
    assert admin.delete("/api/v1/users/" + created["id"]).status_code == 204
    login = admin.post(
        "/api/v1/auth/login",
        json={"username": "reader", "password": "synthetic-test-password-only"},
    )
    assert login.status_code == 401
    other = admin.post(
        "/api/v1/users",
        json={
            "username": "otheradmin",
            "password": "synthetic-test-password-only",
            "role": "admin",
            "display_name": "Other admin",
        },
    ).json()
    assert other["profile"]["display_name"] == "Other admin"
    assert admin.delete("/api/v1/users/" + me["id"]).status_code == 409
    assert admin.delete("/api/v1/users/" + other["id"]).status_code == 204
    assert admin.get("/api/v1/auth/me").json()["username"] == "testadmin"


def test_theme_palettes_save_on_the_profile(admin):
    for theme in (
        "obsidian",
        "parchment",
        "carbon",
        "snow",
        "pine",
        "sage",
        "slate",
        "fog",
        "dusk",
        "mist",
        "dark",
        "light",
    ):
        saved = admin.patch("/api/v1/auth/profile", json={"theme": theme})
        assert saved.status_code == 200, saved.text
        assert saved.json()["profile"]["theme"] == theme
        assert admin.get("/api/v1/auth/me").json()["profile"]["theme"] == theme
    assert admin.patch("/api/v1/auth/profile", json={"theme": "amber"}).status_code == 422
