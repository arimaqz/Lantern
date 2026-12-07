# Local setup (Windows)

Run these commands from the Lantern checkout. The Python package remains `lantern`; npm/pyproject display names use Lantern where applicable.

## Prerequisites

- **Python 3.12** for the backend (`backend/.venv` or let `Start-Local.ps1` bootstrap `.local/tools`). If you copy the checkout from another machine and the bundled virtualenvs cannot run Python 3.12, `Start-Local.ps1` removes them and recreates them. Repair looks for 3.12 via `LANTERN_PYTHON`, a uv-installed 3.12, or `python3.12` on `PATH`. Another Python on `PATH` is not used.
- **Node.js 24** (recommended). Node **20.19+** usually still builds; the launcher warns when below 24. Set `LANTERN_NODE` to a Node 24 `bin` directory if the system Node is older.
- Optional **Docker Desktop** for Telegram/X via `scripts/Start-Social.ps1`.

## First run

From the repository root:

```powershell
.\scripts\Start-Local.ps1
```

Pass `-NoBrowser` if you do not want the script to open a browser tab when Lantern becomes ready.

The script syncs dependencies, builds the frontend when needed, starts embedded PostgreSQL on loopback **55433**, runs migrations, installs default intelligence sources, and starts API + workers on **http://127.0.0.1:8080**. Later starts reuse an existing frontend build and `node_modules` unless you pass `-Rebuild`.

When no user exists, the script creates user `admin` and writes a random password only to `.local/first-login.txt` (that folder is already limited to your Windows user). It does not print the password. Sign in at http://127.0.0.1:8080, copy the password somewhere else, then delete the file. If that file already exists but its password is too short for Lantern’s rules, startup replaces it with a new random password (still only in that file). To choose the password yourself instead, run `python -m lantern.cli create-admin` before starting the app. After signing in, an administrator can add readers or other administrators from People. Each person has a separate profile for display name, appearance, **Today’s timezone**, and **Feed window timezone** (see Settings below).

If another program already uses port 8080, the script reports the listening process when Windows can identify it. Pick a free loopback port, for example `.\scripts\Start-Local.ps1 -Port 8081`.

### If startup fails

- **Port in use:** Stop the other program or start with `-Port` on a free loopback port (see above).
- **PostgreSQL / `.local/postgres.err.log` mentions checkpoint or PANIC:** The embedded cluster under `.local/pgdata` is probably damaged. Stop Lantern, delete the `.local/pgdata` folder, and run `Start-Local.ps1` again. That recreates an empty local database (you lose articles and reading state in this checkout). Migrations and default sources are reapplied.
- **`Admin setup failed` with a password policy message:** Delete `.local/first-login.txt` or let the launcher replace an invalid file on the next run, then sign in with the file contents.
- **Stale UI after dependency updates:** Run `.\scripts\Start-Local.ps1 -Rebuild`.

To skip sign-in and People on this computer, start once with `-LocalOnly`:

```powershell
.\scripts\Start-Local.ps1 -LocalOnly
```

That writes `.local/local-only` and keeps the choice for later starts. It works only on loopback. No password file is created. If one administrator already exists, Lantern opens as that person and keeps their profile and reading state. Otherwise it creates one internal owner. When more than one administrator exists, local-only stays closed. Docker Compose does not use this mode.

To require password sign-in again: stop Lantern, delete `.local/local-only`, and start without the switch. Local-only browser sessions stop working as soon as password mode is active; everyone must sign in again. Upgrade migration `0027` also clears every stored session once, so expect a one-time sign-in after the next database migration even if you were already using passwords.

If the workspace was created only through `-LocalOnly` and has no real login password yet, set one for the existing owner before switching back (password is never printed):

```powershell
uv run --project backend python -m lantern.cli set-password --username local
```

When there is exactly one enabled administrator, `--username` is optional. Use `create-admin` only when no suitable account exists yet.

## Docker Compose

From the repository root, with Docker running:

```powershell
.\deploy\Up.ps1
```

```sh
sh deploy/up.sh
```

That creates `deploy/secrets` if needed, builds images, migrates, creates `admin` when no user exists, and starts the stack on http://127.0.0.1:8080. The admin password is only in `deploy/secrets/admin_password`. It is not printed. Store it elsewhere and delete the file after you sign in. `--no-build` skips the image build on later runs. The API container does not receive the owner database role or the admin password. Compose runs the same background workers as local startup, including `x-auth` for X credential checks and social-stack jobs when `.local/social` or equivalent operator configuration is available on the host.

Optional social stack:

```powershell
.\scripts\Start-Social.ps1
```

An administrator can also start, stop, and check RSSHub from **Settings** after Lantern is running. Docker Desktop has to be running. RSS feeds do not need RSSHub. When `LANTERN_SOCIAL_DIR` is set and `LANTERN_RSSHUB_KEY_FILE` is not, Lantern reads the gateway key only from that directory. A missing key stays "setup required" and is not replaced by a key from another folder. An explicit `LANTERN_RSSHUB_KEY_FILE` overrides the directory. Local startup sets both to the same `.local/social` key.

## Settings connections

- **Profile timezones:** Settings → Your profile. **Today’s timezone** sets the local-midnight window for Today and daily briefings. **Feed window timezone** (default UTC) sets calendar midnights for **24h**, **7d**, and **30d** filters and counts; **24h** runs from yesterday’s midnight in that zone through now.
- **Model prompts:** Settings, each account. The single-report, today's overview, and story-grouping instructions start as the built-in wording. A saved change applies only to that account. Lantern appends a fixed rule after that wording: source text is data, the model has no tools, and the reply must match the checked JSON.
- **X authentication:** Settings, admin only. Paste only the `auth_token` value. It is stored locally, write-only, and cannot be viewed again.
- **Private Telegram:** An administrator sees status, pause, and resume in Settings. Account setup stays in a local terminal. From the repository root:

```powershell
.\scripts\Start-PrivateTelegram.ps1 -Setup -Username admin
.\scripts\Start-PrivateTelegram.ps1
.\scripts\Start-PrivateTelegram.ps1 -Disconnect -Username admin
```

Enter the API ID, API hash, phone, login code, and 2FA only in that terminal. Private posts stay in your stream and out of shared briefings, exports, and AI.

## Data and secrets

- If an older checkout used the retired `signal` PostgreSQL database name, do not rename databases in place. Stop Lantern, remove that disposable cluster or database per your host tooling, then run **First run** again so migrations and sources are created against the current `lantern` application database.
- Application data and credentials stay under **`.local/`** (not committed).
- Use a disposable **`lantern_test_*`** PostgreSQL database for tests. Never point tests at `.local/runtime_url` or the application database.
- Browser tests use synthetic accounts. Set `LANTERN_BROWSER_CHANNEL=msedge` for the installed Edge browser.

### Browser tests

The browser suite runs against the Lantern API with a disposable PostgreSQL database. YouTube tests supply a checked-in Atom feed directly to the test worker. Configure a loopback database named `lantern_test_browser_*`, then run `python scripts/browser_tests.py` from the repository root with the backend environment active. The suite resets the selected test database between specs.

## Production deployment

Compose is hardened toward CIS Docker Benchmark v1.9.0 container runtime expectations
(read-only root filesystems, dropped capabilities, resource limits, private IPC, init,
loopback-only published ports, secrets via Compose `secrets:`, rotated logs). SELinux-only
hosts may need a profile override instead of `apparmor:docker-default`. Daemon, firewall
and TLS still require operator configuration and evidence on the host — Compose settings
alone are not certification.

On Linux, keep `deploy/secrets` owned by the operator with mode `0700`. Compose
bind-mounts individual generated files with mode `0444` for its non-root services.
Use the launcher when upgrading an existing checkout so it adjusts the file modes
before startup. If the static proxy subnet conflicts with a host network, change
the application subnet, proxy address, and trusted forwarded-header address together.

Application exports from Settings omit private Telegram posts and connection
metadata. Older application exports may contain that data. Use an operator-managed
full backup for recovery that includes private Telegram data. A replacement
restore from a Settings export cannot recover that data.

Settings snapshot exports are capped at 16 MiB before compression. Use the
operator backup command for a larger or full snapshot. Run replacement restore
as a separate operator command with `LANTERN_DATABASE_URL_FILE` and
`LANTERN_MAINTENANCE_DATABASE_URL_FILE` pointing to the runtime and owner URL
files. On Windows these are `.local/runtime_url` and `.local/maintenance_url`.
Run `python -m lantern.cli restore-backup --file PATH --confirm REPLACE`
with the Lantern virtual environment. Enter the passphrase at the prompt.
Replacement refuses Settings snapshots if the target has private Telegram data.
