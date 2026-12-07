# Security status

This note summarizes defensive review evidence for Lantern. It is **not** OWASP, WSTG, ASVS, or CIS certification, a penetration test, or host compliance.

Last reviewed: 2026-11-19 (read-only code and Compose review). The WSTG fixture summary in `.local/security/wstg-assessment.json` is dated 2026-11-11 and was not re-run for this note. No dependency CVE scan, image vulnerability scan, or live penetration test was performed in this pass.

## OWASP Top 10:2025

| Category | Status | Notes |
| --- | --- | --- |
| A01 Broken Access Control | implemented_unverified | Session-scoped queries, admin dependencies, CSRF and Origin on mutations; outbound source URLs reject non-public targets (fixture: WSTG-v42-INPV-19). |
| A02 Security Misconfiguration | implemented_unverified | API docs disabled; Compose runtime hardening; loopback publish by default. Host TLS, firewall, and daemon settings are operator-owned and not verified here. |
| A03 Software Supply Chain Failures | planned | Digest-pinned third-party base images; local build tags for app images. SBOM and dependency image scans are not evidenced in this pass. |
| A04 Cryptographic Failures | implemented_unverified | Argon2 passwords, HttpOnly session cookies, secrets via files. Default access is loopback HTTP unless the operator adds TLS. |
| A05 Injection | implemented_unverified | Parameterized SQL, defusedxml for feeds, no `dangerouslySetInnerHTML` in the UI. Fixture coverage includes SQL-shaped search and safe error bodies. |
| A06 Insecure Design | implemented_unverified | Private Telegram excluded from shared briefings and exports; AI calls have no tools. |
| A07 Authentication Failures | implemented_unverified | No default password, login lockout, session rotation. Covered by `backend/tests/test_security.py` and WSTG auth fixtures. |
| A08 Software or Data Integrity Failures | implemented_unverified | Model link fields rejected; briefing citations validated against evidence sets. |
| A09 Security Logging and Alerting Failures | planned | `audit_events` for some admin actions; no centralized alerting pipeline. |
| A10 Mishandling of Exceptional Conditions | implemented_unverified | Daily briefing AI failure keeps CVE sources in the saved title digest. Other paths fail closed where tested. |

## WSTG v4.2

The imported matrix lists **97** scenarios (`scripts/import_wstg.py`, provenance for tag v4.2 in `.local/security/references/wstg-provenance.json`).

The latest local assessment JSON reports **40** automated pass, **55** not applicable, and **2** manual (`WSTG-v42-INFO-07`, `WSTG-v42-INFO-10`). A scenario marked pass there means the bundled pytest, vitest, and optional Playwright run exited 0 when that file was generated—not per-scenario certification.

Scenarios with dedicated `@pytest.mark.wstg` markers in `backend/tests/test_wstg_owasp.py` include CONF-02, CONF-06, CONF-07, CONF-14, ATHN-01/02/04/07/10, SESS-01/02/03/05, ATHZ-01/02/04, INPV-05/11/19, INFO-02/03/04/06/08/09, APIT-02, CLNT-02/06/07/09/13, and ERRH-01. Client scenarios also use `frontend/src/*.test.ts` and `frontend/e2e/wstg-security.spec.ts` when Playwright runs against a live origin.

`scripts/wstg_assessment.py` marks some implemented features (logout, session expiry, XML parsing) as not applicable. Treat that script as a batch gate, not a complete manual test log.

To regenerate the JSON locally (requires disposable test DB and optional live origin):

```sh
python scripts/wstg_assessment.py
```

## CIS Docker Benchmark v1.9.0

Lantern’s Compose files apply **container runtime** controls aimed at v1.9.0 expectations: non-root users for Lantern-built services, read-only root filesystems with tmpfs writes, `cap_drop: [ALL]`, `no-new-privileges`, private IPC, init, CPU/memory/PID limits, rotated `json-file` logging, health checks, digest-pinned Postgres and upstream base images, and **only** `127.0.0.1:8080` published on the main stack.

**Gaps and exceptions**

- The optional RSSHub service does not set a container `user` (allowed by `test_compose_cis.py`).
- `api` and `ai` use `host.docker.internal` for local model access; compromise of those containers could reach host listeners the operator exposes.
- `apparmor:docker-default` may not apply on all hosts (for example Docker Desktop on Windows).
- Docker **daemon** configuration, socket permissions, user namespaces, centralized logging, and image vulnerability scanning are **not** assessed by Compose tests.
- `backend/tests/test_compose_cis.py` maps comments to CIS-style numbers; those comments were **not** checked against the official v1.9.0 PDF in this pass.
- A passing Compose fixture on Windows or macOS does **not** prove Linux host compliance.

When Docker is available:

```sh
uv run --project backend pytest backend/tests/test_compose_cis.py
```

## Reporting issues

Use [.github/SECURITY.md](../.github/SECURITY.md). Do not include secrets, backups, or private post content in reports.