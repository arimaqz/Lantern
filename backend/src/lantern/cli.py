import argparse
import getpass
import secrets
from pathlib import Path

import sqlalchemy as sa

from lantern.config import settings
from lantern.db import engine, maintenance_engine
from lantern.db.schema import sessions, users
from lantern.security.auth import hasher
from lantern.services.accounts import ensure_profile
from lantern.services.backups import replace_restore
from lantern.services.maintenance_fence import RestoreBusy, restore_lock


def set_password(username: str | None, password: str) -> str:
    if len(password) < 14 or password != password.strip() or "\n" in password or "\r" in password:
        raise SystemExit("Password must be at least 14 characters with no surrounding space")
    with engine().begin() as db:
        if username:
            name = username.lower()
            user_id = db.scalar(sa.select(users.c.id).where(users.c.username == name))
            if not user_id:
                raise SystemExit(f"User {name!r} not found.")
        else:
            rows = db.execute(
                sa.select(users.c.id, users.c.username)
                .where(users.c.role == "admin", users.c.disabled.is_(False))
                .order_by(users.c.username)
            ).all()
            if len(rows) != 1:
                raise SystemExit("Pass --username when more than one enabled administrator exists.")
            user_id, name = rows[0]
        db.execute(
            users.update().where(users.c.id == user_id).values(password_hash=hasher.hash(password))
        )
        db.execute(sessions.delete().where(sessions.c.user_id == user_id))
        ensure_profile(db, user_id, name)
    return name


def ensure_admin(username: str, password: str) -> str:
    if not _password_meets_policy(password):
        raise SystemExit("Password must be at least 14 characters with no surrounding space")
    name = username.lower()
    with engine().begin() as db:
        if db.scalar(sa.select(users.c.id).where(users.c.username == name)):
            return "exists"
        user_id = db.scalar(
            users.insert()
            .values(username=name, password_hash=hasher.hash(password), role="admin")
            .returning(users.c.id)
        )
        ensure_profile(db, user_id, name)
    return "created"


def _password_meets_policy(password: str) -> bool:
    return (
        len(password) >= 14
        and password == password.strip()
        and "\n" not in password
        and "\r" not in password
    )


def _password_from_file(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"Password file not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def _write_password(path: Path, password: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(password + "\n", encoding="utf-8")
    path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="Create the first admin user")
    create.add_argument("--username", default="admin")
    create.add_argument(
        "--password-file",
        type=Path,
        help="Read the admin password from a protected file (no prompt)",
    )
    create.add_argument(
        "--generate",
        type=Path,
        metavar="PATH",
        help="Create a random password, store it only in this file, and create the admin",
    )
    passwd = sub.add_parser(
        "set-password",
        help="Set the login password for an existing user (clears that user's sessions)",
    )
    passwd.add_argument(
        "--username",
        help="Account to update (default: the only enabled administrator)",
    )
    passwd.add_argument(
        "--password-file",
        type=Path,
        help="Read the new password from a protected file (no prompt)",
    )
    restore = sub.add_parser(
        "restore-backup",
        help="Replace application data from an encrypted .lantern backup file (owner DB role)",
    )
    restore.add_argument("--file", type=Path, required=True)
    restore.add_argument("--confirm", default="")
    args = parser.parse_args()

    if args.command == "create-admin":
        if args.password_file and args.generate:
            raise SystemExit("Use either --password-file or --generate")
        generated = False
        replaced_invalid_file = False
        if args.generate:
            if args.generate.is_file():
                password = _password_from_file(args.generate)
                if not _password_meets_policy(password):
                    password = secrets.token_urlsafe(18)
                    generated = True
                    replaced_invalid_file = True
            else:
                password = secrets.token_urlsafe(18)
                generated = True
        elif args.password_file:
            password = _password_from_file(args.password_file)
        else:
            password = getpass.getpass("New admin password (minimum 14 characters): ")
            if password != getpass.getpass("Confirm password: "):
                raise SystemExit("Password confirmation did not match")
        status = ensure_admin(args.username, password)
        if status == "exists":
            print(f"Admin {args.username.lower()} already exists.")
            return
        if generated:
            _write_password(args.generate, password)
        if args.generate:
            msg = (
                f"Admin {args.username.lower()} created. Password file: {args.generate}. "
                "Sign in, store the password elsewhere, then delete that file."
            )
            if replaced_invalid_file:
                msg = (
                    f"Replaced invalid password in {args.generate} with a new random password. "
                    + msg
                )
            print(msg)
            return
        print(f"Admin {args.username.lower()} created. Sign in through the local interface.")
        if args.password_file:
            print(f"Initial password is in {args.password_file}.")
        return

    if args.command == "set-password":
        if args.password_file:
            password = _password_from_file(args.password_file)
        else:
            password = getpass.getpass("New password (minimum 14 characters): ")
            if password != getpass.getpass("Confirm password: "):
                raise SystemExit("Password confirmation did not match")
        name = set_password(args.username, password)
        print(f"Password updated for {name}. Sign in through the local interface.")
        return

    if args.command == "restore-backup":
        if not settings().maintenance_elevated:
            raise SystemExit("Set LANTERN_MAINTENANCE_DATABASE_URL to the owner database role")
        if args.confirm != "REPLACE":
            raise SystemExit("Pass --confirm REPLACE to authorize full replacement")
        passphrase = getpass.getpass("Backup passphrase: ")
        raw = args.file.read_bytes()
        try:
            with restore_lock(engine()):
                result = replace_restore(maintenance_engine(), raw, passphrase)
        except RestoreBusy as exc:
            raise SystemExit(str(exc)) from None
        print(f"Restore complete ({result['rows']} rows). Sessions were cleared; sign in again.")
        return


if __name__ == "__main__":
    main()
