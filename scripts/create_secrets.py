"""Generate local Compose credentials without printing values or replacing existing files."""
import secrets
from pathlib import Path
from urllib.parse import quote

root = Path(__file__).resolve().parents[1] / "deploy/secrets"
if root.exists():
    raise SystemExit("Secret directory exists; preserve it. Rotation is a separate operator action.")
root.mkdir(mode=0o700)
owner, runtime = secrets.token_urlsafe(40), secrets.token_urlsafe(40)
values = {"owner_password": owner, "runtime_password": runtime,
          "owner_url": f"postgresql+psycopg://lantern_owner:{quote(owner)}@db:5432/lantern",
          "runtime_url": f"postgresql+psycopg://lantern_runtime:{quote(runtime)}@db:5432/lantern"}
for name, value in values.items():
    path = root / name
    path.write_text(value, encoding="utf-8")
    path.chmod(0o444)  # Compose bind mounts preserve mode; parent directory is private.
print("Credentials created in deploy/secrets. Restrict Windows ACLs before shared-host use.")
