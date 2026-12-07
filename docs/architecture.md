# Architecture map (for agents)

This file orients automated work. Product behavior remains defined by code, [README.md](../README.md), and [setup.md](../setup.md). [AGENTS.md](../AGENTS.md) is the authoritative operating contract.

## Backend modules

| Path | Owns | May call | Must not |
| --- | --- | --- | --- |
| `domain/` | Pure policy, windows, schedules, content rules | stdlib and defusedxml | FastAPI, SQLAlchemy, HTTP clients, provider SDKs |
| `db/` | Engine, schema, migrations | SQLAlchemy | Business workflows |
| `ingestion/` | Fetch, parse, normalize; returns DTOs | `domain/`, reviewed fetch policy | Direct DB writes |
| `services/` | Use cases, transaction boundaries | `db/`, `domain/`, `ingestion/`, `ai/`, `security/` | Long sync worker loops in API handlers |
| `api/` | AuthN/Z, validation, HTTP | `services/` | Scraping, inference, worker loops |
| `jobs/` | Scheduling, leases, retries, worker entrypoints | `services/`, `ingestion/`, `ai/` | Network/AI inside open DB transactions |
| `ai/` | Providers, prompts, schema validation | Local model HTTP only | Source fetch, tools, code execution |
| `security/` | Sessions, CSRF, crypto helpers | `db/` | Product features |

## Frontend

`frontend/src/` — React/TypeScript UI. Uses generated API types and shared tokens in `frontend/src/ui.ts`. Never holds service secrets or calls PostgreSQL, RSSHub, or inference directly.

## Trust boundaries

```
Browser  →  API (session + CSRF)  →  services  →  PostgreSQL
Workers  →  ingestion fetch policy  →  public internet
Workers  →  ai providers  →  operator-approved local model endpoints
Private Telegram  →  owner stream only; excluded from shared briefings, exports, and public AI inputs
```

## Local worker entrypoints

`scripts/Start-Local.ps1` starts the API (uvicorn) plus background workers. Most workers use `python -m lantern.jobs.worker` with the argument below; **x-auth** uses `python -m lantern.jobs.x_credentials`:

| Process | Module argument | Role |
| --- | --- | --- |
| scheduler | `scheduler` | Durable job scheduling |
| ingest | `poll` | Source polling |
| source-checks | `source-checks` | Health probes |
| briefing | `briefing` | Digest generation |
| catalog | `catalog` | CVE/KEV catalog sync |
| ai | `summary` | Summary queue |
| x-auth | `lantern.jobs.x_credentials` | X credential checks |

Compose runs the same worker set in containers; private Telegram may use a separate profile when enabled.

## Tests to run by area

Run only what matches your change. A command listed here is guidance, not evidence of a new passing run unless you execute it.

| Area | Typical tests |
| --- | --- |
| Auth, CSRF, sessions | `backend/tests/test_security.py`, `backend/tests/test_wstg_owasp.py`, `backend/tests/test_accounts.py` |
| Outbound fetch / SSRF | `backend/tests/test_fetch_transport.py` |
| Reader, feed, windows | `backend/tests/test_reader.py`, `backend/tests/test_windows.py`, `backend/tests/test_publication_time.py` |
| Daily briefings, prompts | `backend/tests/test_daily_prompt.py`, `backend/tests/test_batch_features.py`, `backend/tests/test_lantern.py` |
| Since briefing / overview | `backend/tests/test_improvements.py` |
| Watchlists | `backend/tests/test_watchlists.py` |
| CVE / KEV catalog | `backend/tests/test_cve.py`, `backend/tests/test_kev.py` |
| Digest schedules / DST | `backend/tests/test_schedules.py` |
| Private Telegram | `backend/tests/test_personal_stream.py`, `backend/tests/test_telegram_worker.py` |
| Backups | `backend/tests/test_backup.py` |
| Compose runtime | `backend/tests/test_compose_cis.py` (requires Docker CLI) |
| Frontend UI | `npm --prefix frontend run lint`, `typecheck`, `test -- --run` |

Default backend contract from repo root:

```sh
uv run --project backend pytest backend/tests -m "not live" --strict-markers
```

## Documentation set

- [README.md](../README.md) — product overview and operator entry
- [setup.md](../setup.md) — Windows-first setup and Settings behavior
- [docs/security-status.md](security-status.md) — human security evidence (not certification)
- This file — agent orientation

Do not add further markdown unless a human explicitly requests it (see AGENTS.md).