import argparse
import getpass
from pathlib import Path

from lantern.db import engine
from lantern.services.backups import backup, restore

parser = argparse.ArgumentParser(description="Encrypted Lantern snapshot; passphrases are never command arguments")
parser.add_argument("action", choices=["backup", "restore"])
parser.add_argument("file", type=Path)
args = parser.parse_args()
password = getpass.getpass("Backup passphrase (minimum 14 characters): ")
if args.action == "backup" and password != getpass.getpass("Confirm passphrase: "):
    raise SystemExit("Passphrases do not match")
try:
    result = (backup if args.action == "backup" else restore)(engine(), args.file, password)
except ValueError as exc:
    raise SystemExit(str(exc)) from None
print(result)
