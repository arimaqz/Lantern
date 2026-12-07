"""Create missing Compose secrets, migrate, bootstrap the first admin, and start Lantern.

The admin password is written only to deploy/secrets/admin_password. It is not printed.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "-f", str(ROOT / "deploy" / "compose.yaml")]
SECRETS = ROOT / "deploy" / "secrets"


def run(args: list[str]) -> None:
    completed = subprocess.run([*COMPOSE, *args], cwd=ROOT)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def ensure_secrets() -> None:
    if not SECRETS.exists():
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "create_secrets.py")], cwd=ROOT, check=True
        )
    password = SECRETS / "admin_password"
    if not password.exists():
        SECRETS.mkdir(mode=0o700, exist_ok=True)
        password.write_text(secrets.token_urlsafe(18) + "\n", encoding="utf-8")
        password.chmod(0o444)  # The non-root bootstrap service reads this bind mount.
    if os.name != "nt":
        SECRETS.chmod(0o700)
        for name in ("owner_password", "runtime_password", "owner_url", "runtime_url", "admin_password"):
            (SECRETS / name).chmod(0o444)


def main() -> None:
    build = "--no-build" not in sys.argv
    ensure_secrets()
    if build:
        run(["build"])
    run(["up", "-d", "--wait", "--wait-timeout", "90", "db"])
    run(["--profile", "tools", "run", "--rm", "migrate"])
    run(["--profile", "tools", "run", "--rm", "bootstrap"])
    run(["up", "-d", "--wait", "--wait-timeout", "120"])
    print("Lantern is ready at http://127.0.0.1:8080")


if __name__ == "__main__":
    main()
