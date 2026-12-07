# Lantern

A self-hosted cybersecurity intelligence reader built with FastAPI, React/TypeScript,
PostgreSQL and durable background jobs. This is a tested development build.
Setup is in [setup.md](setup.md).

![homepage.png](./images/homepage.png)

## Start locally on Windows

Requires **Python 3.12** and **Node.js 24** (Node **20.19+** usually still builds; set `LANTERN_NODE` to a newer `bin` directory when needed). The script bootstraps `.local/tools`, pinned dependencies, and embedded PostgreSQL on first run.

Open PowerShell in this folder and run:

```powershell
.\scripts\Start-Local.ps1
```

Use `-Port 8081` (or another free loopback port) only when **8080** is taken; the script names the listening process when Windows can. Use `-Rebuild` after frontend dependency changes. Later starts reuse `node_modules` and `frontend/dist/` unless you pass `-Rebuild`.

First run creates user `admin` with a random password only in `.local/first-login.txt` (not printed). Open **http://127.0.0.1:8080** (or your `-Port`), sign in, store the password elsewhere, then delete that file. There is no default password or public registration. Pass `-LocalOnly` to open without sign-in or People on loopback (saved in `.local/local-only`). Set `LANTERN_PYTHON` if Python 3.12 is not on `PATH`. The app binds loopback **8080** (or `-Port`) and Postgres **55433**. Keep the terminal open; press Enter to stop the app and embedded database. Credentials, logs, and data stay under `.local/` (Windows ACL limited to you). Do not use this launcher against a production database; use **Linux Compose** below for deployment.

People, local-only revert, and migration session reset: [setup.md](setup.md). Port conflicts, damaged `.local/pgdata`, and password-file issues: [setup.md](setup.md) **If startup fails**.

## What works

- Authentication, logout/revocation, admin source controls and CSRF protection. Administrators add, edit, and remove people from People. Each account keeps its own profile. `-LocalOnly` is an explicit setup choice that skips sign-in and People on loopback. The X `auth_token` is a write-only field in Settings (admin). Private Telegram account setup stays in a local terminal; Settings shows status, pause, and resume only ([setup.md](setup.md)). Owner-visible private posts stay in the personal stream and out of shared briefings, exports, and AI.
- Overview, searchable feed and responsive reader; persisted read/save state.
  **Since your last briefing** summarizes new stories, substantive revisions, and KEV
  catalog rows Lantern synced after the briefing window. Admin **source run history**
  explains quiet vs failed checks.
- RSS/Atom and opt-in **YouTube channel** sources, bounded previews, editing, archiving,
  pause/resume and refresh.
  JSON and **OPML** import/export for RSS subscriptions (OPML preview makes no outbound calls).
- Named **saved collections** with per-item notes and Markdown export (articles and CVE IDs).
- Personal **story grouping** corrections (show solo, merge with another story, undo).
- PostgreSQL jobs with scheduling, retries, source health, leases and fencing.
- Original publisher links, deduplication and content revisions.
- Ollama, LM Studio, Unsloth Desktop, and optional **Laya Multilingual** (operator-run, live-unverified) adapters; model discovery and UI selection; strict local summaries, caching, provenance and backend-generated URL footers. Settings shows built-in prompts for a single report, today's overview, and story grouping (per-account overrides; server-appended JSON rule). Summaries, today's briefings, and story grouping share one queue. AI servers and models are not installed automatically.
- Source-linked digests, daily/weekly timezone-aware schedules and Markdown export.
- Encrypted snapshots: `scripts/backup.py restore` needs an empty migrated database; owner-role `python -m lantern.cli restore-backup --confirm REPLACE` replaces data in an existing database (see [setup.md](setup.md)). Restore path is covered by automated tests.
- UI: pinned Tailwind CSS 4.3.3 (Vite plugin), shared recipes in `frontend/src/ui.ts`, theme tokens in `frontend/src/style.css`, locally bundled Inter, Vazirmatn, and Geist Mono (no CDN). Default theme Glacier Light / Graphite & Cobalt; additional light/dark pairs in Settings. Sources grouped by platform in the UI.

## YouTube channels

Choose **YouTube channel** in Sources. No YouTube account, API key, or RSSHub is required.

Supported inputs for this release:

- Channel URL: `https://www.youtube.com/channel/UC…` (24-character channel ID)
- Native Atom feed URL: `https://www.youtube.com/feeds/videos.xml?channel_id=UC…`

`@handle` links, watch/playlist/search URLs, and video links are rejected with guidance to
paste a channel URL instead.

Lantern polls the public Atom feed, imports recent uploads (title, publication time, and
description when the feed includes it), and links each item to
`https://www.youtube.com/watch?v=…`. Summaries use the **video description** only when
present; Lantern does not download, watch, or transcribe video audio. Duplicate subscriptions
to the same channel are blocked whether you add YouTube or RSS/Atom.

Live compatibility with youtube.com is operator-dependent; fixture and browser tests use a
synthetic channel ID and do not prove upstream availability.

**LiveOverflow** and **John Hammond** appear under **Sources → YouTube → Suggested channels**
until you add them. YouTube is opt-in: a fresh install has no active YouTube subscriptions
until an admin adds one or imports it. Existing YouTube sources keep their enabled or paused
state across upgrades.

```text
LiveOverflow    https://www.youtube.com/channel/UClcE-kVhqyiHCcjYwcpfj9w
John Hammond    https://www.youtube.com/channel/UCVeW9qkBjo3zosnqUbG7CFw
```

Live pytest (explicit opt-in, outbound fetch to youtube.com):

```powershell
$env:LANTERN_LIVE_TESTS = "1"
uv run --project backend pytest backend/tests/test_youtube_live.py -m live --strict-markers
```

## Telegram and X

```powershell
.\scripts\Start-Social.ps1
.\scripts\Start-Local.ps1
```

`Start-Social.ps1` needs Docker Desktop. Use `-Port` on `Start-Local.ps1` only when loopback **8080** is already in use. Choose RSS / Telegram / X in Sources. An administrator starts, stops, and checks RSSHub from Settings. The X `auth_token` is write-only in Settings; `Start-Local.ps1` runs the local credential manager (`x-auth`). The saved token cannot be viewed again. Private Telegram setup stays in a local terminal ([setup.md](setup.md)). No browser credentials, private Telegram sessions, or media are acquired automatically.

## RSS feeds checked live

On 2026-10-29, **Krebs on Security** (10 entries), **CISA alerts** (30 entries) and
**CERT-EU advisories** (10 entries) passed this implementation's fetch and parsing checks.
**Krebs on Security** and **CERT-EU advisories** are default sources installed on first run.
The CISA alerts URL below is not in the default catalog — add it manually if you want it:

```text
https://krebsonsecurity.com/feed/
https://www.cisa.gov/cybersecurity-advisories/alerts.xml
https://cert.europa.eu/publications/security-advisories-rss
```

Other checks were inconclusive: the consolidated CISA feed hit size/DNS failures,
Schneier returned 403, and MSRC exceeded the 500-entry limit. Keep the limits; choose
appropriately scoped feeds.
That 2026-10-29 RSS check did not test social adapters. See **Telegram and X** above for current support and authentication gates.

## Linux Compose deployment

The supported deployment binds to loopback. The GitHub verification workflow
includes a clean Linux Compose boot, sign-in, source import, and API restart.
Check that job for release-specific results. Public hosting and host hardening
require separate deployment validation.

```sh
sh deploy/up.sh
```

On Windows: `.\deploy\Up.ps1`. The same command creates secrets if needed, migrates,
bootstraps user `admin` when none exists, and starts the stack. The password is only in
`deploy/secrets/admin_password` and is not printed. The long-running API does not receive
the owner database role or that password file.

Only the proxy publishes a loopback port. The application uses a restricted runtime DB
role; migration credentials are separate. Protect generated secret files on the host.
Public deployment, host egress rules, TLS, image scans and Linux host assessment need
operator configuration and testing. Compose networks alone do not establish egress policy.
Pinned image digests currently target Linux amd64.

Compose files apply **CIS Docker Benchmark v1.9.0-oriented** container runtime controls:
non-root users for Lantern-built services, digest-pinned third-party images, read-only
roots with explicit tmpfs writes, `cap_drop: [ALL]`, `no-new-privileges`, default AppArmor
profile (on capable Linux hosts), private IPC, an init process, CPU/memory/`pids` limits,
rotated `json-file` logging, health checks, and loopback-only port publishes. Optional
`deploy/compose.social.yaml` uses the same baseline; the pinned RSSHub image does not set
a container `user`. This is **not** Docker daemon or host compliance — validate the engine,
firewall, TLS termination and host LSM on your Linux server separately. See
[docs/security-status.md](docs/security-status.md) for OWASP/WSTG/CIS evidence notes. When
the Docker CLI is available, `uv run --project backend pytest backend/tests/test_compose_cis.py`
parses the rendered Compose config as fixture evidence.

## Development and tests

```sh
uv sync --project backend --frozen --all-groups
uv run --project backend ruff check backend
uv run --project backend ruff format --check backend
uv run --project backend mypy --config-file backend/pyproject.toml backend/src
uv run --project backend pytest backend/tests -m "not live" --strict-markers
npm --prefix frontend ci
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run test -- --run
npm --prefix frontend run build
docker compose -f deploy/compose.yaml config --quiet
```

Backend tests require an explicitly selected, disposable PostgreSQL `DATABASE_URL` whose
database name starts with `lantern_test`. They refuse other database names. They truncate
that test database and create/remove a uniquely named restore-test database. Use a
test-only role able to create databases. Do not point tests at application data.

Browser tests use a disposable `lantern_test_*` database and synthetic accounts,
not real passwords or upstream services. See [setup](setup.md).
Core response types are generated from OpenAPI. Regenerate after response changes:

```sh
uv run --project backend python scripts/export_openapi.py
npm --prefix frontend run api:generate
```

## Backup and restore

With the intended `DATABASE_URL`/`LANTERN_DATABASE_URL_FILE` and backend dependencies:

```sh
uv run --project backend python scripts/backup.py backup /protected/path/lantern.backup
uv run --project backend python scripts/backup.py restore /protected/path/lantern.backup
```

`scripts/backup.py restore` requires an **empty** migrated database at the current schema
version. To replace data in an existing database, use the owner-role command in
[setup.md](setup.md) (`python -m lantern.cli restore-backup --confirm REPLACE`).

Passphrases are prompted, never command arguments. Snapshots use AES-GCM and scrypt,
are capped at 256 MiB uncompressed, and contain account password hashes and article
data. Protect them and keep the passphrase separately. `scripts/backup.py restore` requires an **empty,
migrated database at this release's schema version** and does not overwrite existing
application records. `restore-backup --confirm REPLACE` is the owner-role path that replaces an existing database. Active sessions are deliberately excluded from snapshots. For larger deployments,
use an operator-managed PostgreSQL backup procedure and test it in isolation.

## Integration status

RSS/Atom, the reader, the CVE catalog, and local AI adapters have automated
fixtures. Live model behavior depends on the server and model you choose.
The CVE catalog merges NVD publication metadata with CISA’s Known Exploited
Vulnerabilities (KEV) list. **Published** windows follow NVD publication time;
**Recently added to KEV** follows CISA’s `dateAdded` (a CVE added to KEV today
does not appear as published today). The overview adds **New to CISA KEV** (seven calendar days in **Feed window
timezone**, KEV sort). Each normalized CVE ID has a shareable in-app detail URL
(`?view=cve&cve_id=…`); catalog search can surface an exact ID even when filters
hide it. **Watchlists** let you add CVE ID rules in the UI; the background matcher
also supports keyword, vendor, and product rules against intelligence reports and
the KEV catalog. Matches land in a personal inbox after the match job runs; preview
shows current hits without creating unread entries. KEV sync is separate from NVD sync and
shows its own freshness on the CVE page. Source:
https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json
Public Telegram and X require an optional RSSHub gateway. Private Telegram
requires separate operator setup and is exercised with synthetic fixtures.
Overview shows reports published since local midnight in **Today’s timezone**; **All intelligence** is the full archive. Configuration uses `LANTERN_*` environment variables; the Python package is `lantern`. See [setup](setup.md) for deployment and recovery. Security evidence (not certification) is in [docs/security-status.md](docs/security-status.md). Report issues through the [security policy](.github/SECURITY.md).

## License

Lantern is available under the [MIT License](LICENSE). Bundled third-party
assets retain their own license notices.
