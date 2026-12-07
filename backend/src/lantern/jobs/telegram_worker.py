"""Optional isolated Telethon worker. No media, joins, sends, or public writes."""

import asyncio
import hashlib
import logging
from datetime import datetime, timedelta

import sqlalchemy as sa
from cryptography.exceptions import InvalidTag
from sqlalchemy.exc import SQLAlchemyError

from lantern.db import engine
from lantern.db.schema import now, users
from lantern.db.schema import private_connections as connections
from lantern.security.telegram_session import load
from lantern.services.private_telegram import commit_batch, connection

CATCH_PAGE = 50
EDIT_WINDOW = 20
CATCH_PAGES_PER_POLL = 8


async def _message_payload(client, peer, message):
    from telethon import functions

    if not message.message:
        return None
    exported = await client(functions.channels.ExportMessageLinkRequest(peer, message.id))
    return {
        "id": message.id,
        "text": message.message,
        "published_at": message.date,
        "original_url": exported.link,
    }


async def collect(config, client_factory=None):
    from telethon import TelegramClient, errors, types
    from telethon.sessions import StringSession

    credentials = load(config["owner_id"])
    factory = client_factory or TelegramClient
    client = factory(
        StringSession(credentials["session"]),
        credentials["api_id"],
        credentials["api_hash"],
        connection_retries=1,
        request_retries=1,
        auto_reconnect=True,
        flood_sleep_threshold=0,
        timeout=15,
    )
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise PermissionError("auth_required")
        for channel in credentials["channels"]:
            if channel["id"] not in {c["id"] for c in config["allowed_channels"]}:
                continue
            peer = types.InputPeerChannel(channel["id"], channel["access_hash"])
            key = str(channel["id"])
            checkpoints = dict(config["checkpoints"])
            cursor = int(checkpoints.get(key, 0))
            latest = [m async for m in client.iter_messages(peer, limit=1)]
            latest_id = latest[0].id if latest else cursor
            pages = 0
            while cursor < latest_id and pages < CATCH_PAGES_PER_POLL:
                batch = [
                    m
                    async for m in client.iter_messages(
                        peer, min_id=cursor, limit=CATCH_PAGE, reverse=True
                    )
                ]
                if not batch:
                    break
                collected = []
                batch_max = cursor
                for message in sorted(batch, key=lambda m: m.id):
                    batch_max = max(batch_max, message.id)
                    payload = await _message_payload(client, peer, message)
                    if payload:
                        collected.append(payload)
                commit_batch(
                    config["owner_id"],
                    channel["id"],
                    channel["name"],
                    collected,
                    batch_max,
                )
                config = connection(config["owner_id"])
                checkpoints = dict(config["checkpoints"])
                cursor = int(checkpoints.get(key, batch_max))
                pages += 1
                if len(batch) < CATCH_PAGE:
                    break

            recent = [m async for m in client.iter_messages(peer, limit=EDIT_WINDOW)]
            edit_payloads = []
            hold_checkpoint = int(connection(config["owner_id"])["checkpoints"].get(key, cursor))
            for message in sorted(recent, key=lambda m: m.id):
                payload = await _message_payload(client, peer, message)
                if payload:
                    edit_payloads.append(payload)
            if edit_payloads:
                commit_batch(
                    config["owner_id"],
                    channel["id"],
                    channel["name"],
                    edit_payloads,
                    hold_checkpoint,
                )
    except errors.FloodWaitError as exc:
        set_status(
            config["owner_id"],
            "rate_limited",
            "telegram_flood_wait",
            retry_seconds=max(exc.seconds, 1),
        )
    except (errors.AuthKeyError, errors.UnauthorizedError, PermissionError):
        set_status(config["owner_id"], "auth_required", "telegram_reauthorization_required", False)
    except errors.ChannelPrivateError:
        set_status(config["owner_id"], "access_revoked", "telegram_channel_access_revoked", False)
    except (OSError, TimeoutError, errors.RPCError, ValueError):
        set_status(config["owner_id"], "unavailable", "telegram_connection_failed")
    finally:
        await client.disconnect()


def set_status(owner, status, error, enabled=None, retry_seconds=None):
    values = {"status": status, "safe_error_code": error, "last_check_at": now()}
    if enabled is not None:
        values["enabled"] = enabled
    with engine().begin() as db:
        if retry_seconds:
            row = (
                db.execute(
                    sa.select(connections).where(connections.c.owner_id == owner).with_for_update()
                )
                .mappings()
                .one()
            )
            values["checkpoints"] = {
                **row["checkpoints"],
                "retry_after": (now() + timedelta(seconds=retry_seconds)).isoformat(),
            }
        db.execute(
            connections.update()
            .where(connections.c.owner_id == owner, connections.c.enabled.is_(True))
            .values(**values)
        )


async def main():
    logging.getLogger("telethon").setLevel(logging.CRITICAL)
    pause = 60
    while True:
        try:
            with engine().connect() as db:
                configs = [
                    dict(r)
                    for r in db.execute(
                        sa.select(connections)
                        .join(users, users.c.id == connections.c.owner_id)
                        .where(connections.c.enabled.is_(True), users.c.disabled.is_(False))
                    ).mappings()
                ]
            for config in configs:
                retry = config["checkpoints"].get("retry_after")
                if retry and datetime.fromisoformat(retry) > now():
                    continue
                key = int.from_bytes(
                    hashlib.sha256(str(config["owner_id"]).encode()).digest()[:8], signed=True
                )
                with engine().connect().execution_options(isolation_level="AUTOCOMMIT") as lease:
                    if not lease.scalar(sa.text("SELECT pg_try_advisory_lock(:key)"), {"key": key}):
                        continue
                    try:
                        config = connection(config["owner_id"])
                        retry = config["checkpoints"].get("retry_after")
                        retry_due = retry and datetime.fromisoformat(retry) > now()
                        if not config["enabled"] or retry_due:
                            continue
                        await asyncio.wait_for(collect(config), timeout=180)
                    except (OSError, TimeoutError, ValueError, InvalidTag):
                        set_status(config["owner_id"], "unavailable", "telegram_connection_failed")
                    finally:
                        lease.execute(sa.text("SELECT pg_advisory_unlock(:key)"), {"key": key})
            pause = 60
        except SQLAlchemyError:
            logging.exception("telegram_worker_database_unavailable")
            pause = min(300, pause * 2)
        except Exception:
            logging.exception("telegram_worker_unexpected")
            pause = min(120, pause * 2)
        await asyncio.sleep(pause)


if __name__ == "__main__":
    asyncio.run(main())
