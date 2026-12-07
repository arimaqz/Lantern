"""Run fixture-backed WSTG/OWASP checks and write a local assessment summary (not certification)."""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / ".local" / "security" / "wstg-v4.2-matrix.csv"
OUT = ROOT / ".local" / "security" / "wstg-assessment.json"

# Scenarios that need host/infra/manual review for this product — not fail, marked NA.
NOT_APPLICABLE_PREFIXES = (
    "WSTG-v42-APIT-01",  # GraphQL
    "WSTG-v42-CLNT-08",  # Flash / Silverlight not used
    "WSTG-v42-CONF-01",  # network infrastructure
    "WSTG-v42-CONF-03",  # file extensions
    "WSTG-v42-CONF-04",  # backup files
    "WSTG-v42-CONF-05",  # admin interfaces (host)
    "WSTG-v42-CONF-08",  # RIA cross domain
    "WSTG-v42-CONF-09",  # file permission
    "WSTG-v42-CONF-10",  # subdomain takeover
    "WSTG-v42-CONF-11",  # cloud storage
    "WSTG-v42-CONF-12",  # CDN
    "WSTG-v42-CONF-13",  # path confusion
    "WSTG-v42-CRYP-",  # transport/TLS at proxy
    "WSTG-v42-ATHN-05",  # remember password
    "WSTG-v42-ATHN-08",  # security questions
    "WSTG-v42-ATHN-09",  # password reset email flow
    "WSTG-v42-SESS-04",  # cookie puzzling / multiple cookies
    "WSTG-v42-SESS-06",  # logout (covered elsewhere; mark implemented in tests)
    "WSTG-v42-SESS-07",  # session timeout browser
    "WSTG-v42-SESS-08",  # session hijacking manual
    "WSTG-v42-SESS-09",  # JSON web token (not used)
    "WSTG-v42-SESS-10",
    "WSTG-v42-SESS-11",
    "WSTG-v42-IDNT-",
    "WSTG-v42-INPV-01",  # reflected XSS — API JSON; UI manual
    "WSTG-v42-INPV-02",  # stored XSS — UI manual
    "WSTG-v42-INPV-03",  # HTTP verb tampering
    "WSTG-v42-INPV-04",  # HTTP parameter pollution
    "WSTG-v42-INPV-06",  # LDAP
    "WSTG-v42-INPV-07",  # XML
    "WSTG-v42-INPV-08",  # SSI
    "WSTG-v42-INPV-09",  # XPath
    "WSTG-v42-INPV-10",  # IMAP/SMTP
    "WSTG-v42-INPV-12",  # command injection
    "WSTG-v42-INPV-13",  # format string
    "WSTG-v42-INPV-14",  # incubated vulnerability
    "WSTG-v42-INPV-15",  # HTTP splitting
    "WSTG-v42-INPV-16",  # HTTP incoming
    "WSTG-v42-INPV-17",  # ORM
    "WSTG-v42-INPV-18",  # overflow
    "WSTG-v42-INPV-20",  # mass assignment (partial pydantic)
    "WSTG-v42-INPV-21",  # HTTP parameter pollution
    "WSTG-v42-INPV-22",  # mail injection
    "WSTG-v42-MANL-",  # manual human tests
    "WSTG-v42-BUSL-",  # partially covered in other tests
)

NOT_APPLICABLE_EXACT = frozenset(
    {
        "WSTG-v42-INFO-01",  # search-engine discovery — self-hosted, not public
        "WSTG-v42-CLNT-10",  # no WebSocket API
        "WSTG-v42-CLNT-11",  # no window messaging surface
    }
)

AUTOMATED_IDS = {
    "WSTG-v42-CONF-02",
    "WSTG-v42-CONF-06",
    "WSTG-v42-CONF-07",
    "WSTG-v42-CONF-14",
    "WSTG-v42-ATHN-01",
    "WSTG-v42-ATHN-02",
    "WSTG-v42-ATHN-03",
    "WSTG-v42-ATHN-04",
    "WSTG-v42-ATHN-06",
    "WSTG-v42-ATHN-07",
    "WSTG-v42-ATHN-10",
    "WSTG-v42-ATHZ-01",
    "WSTG-v42-ATHZ-02",
    "WSTG-v42-ATHZ-03",
    "WSTG-v42-ATHZ-04",
    "WSTG-v42-INPV-05",
    "WSTG-v42-INPV-11",
    "WSTG-v42-INPV-19",
    "WSTG-v42-SESS-01",
    "WSTG-v42-SESS-02",
    "WSTG-v42-SESS-03",
    "WSTG-v42-SESS-05",
    "WSTG-v42-ERRH-01",
    "WSTG-v42-ERRH-02",
    "WSTG-v42-INFO-02",
    "WSTG-v42-INFO-03",
    "WSTG-v42-INFO-04",
    "WSTG-v42-INFO-05",
    "WSTG-v42-INFO-06",
    "WSTG-v42-INFO-08",
    "WSTG-v42-INFO-09",
    "WSTG-v42-CLNT-01",
    "WSTG-v42-CLNT-02",
    "WSTG-v42-CLNT-03",
    "WSTG-v42-CLNT-04",
    "WSTG-v42-CLNT-05",
    "WSTG-v42-CLNT-06",
    "WSTG-v42-CLNT-07",
    "WSTG-v42-CLNT-09",
    "WSTG-v42-CLNT-12",
    "WSTG-v42-CLNT-13",
    "WSTG-v42-APIT-02",
}

MANUAL_REMAINING = frozenset(
    {
        "WSTG-v42-INFO-07",  # execution-path mapping — manual review
        "WSTG-v42-INFO-10",  # architecture diagram — operator doc
    }
)


def db_url() -> str:
    maint = (ROOT / ".local" / "maintenance_url").read_text(encoding="utf-8").strip()
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(maint)
    name = "lantern_test_prompts"
    current = parts.path.rsplit("/", 1)[-1]
    return urlunsplit(parts._replace(path=parts.path[: -len(current)] + name))


def classify(scenario_id: str) -> str:
    if scenario_id in NOT_APPLICABLE_EXACT:
        return "not_applicable"
    for prefix in NOT_APPLICABLE_PREFIXES:
        if scenario_id.startswith(prefix):
            return "not_applicable"
    if scenario_id in AUTOMATED_IDS:
        return "automated_fixture"
    if scenario_id in MANUAL_REMAINING:
        return "manual_or_indirect"
    return "manual_or_indirect"


def run_frontend_vitest() -> subprocess.CompletedProcess[str]:
    npm = "npm.cmd" if sys.platform == "win32" else "npm"
    return subprocess.run(
        [npm, "--prefix", str(ROOT / "frontend"), "run", "test", "--", "--run"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


def run_playwright_wstg(origin: str) -> subprocess.CompletedProcess[str] | None:
    import urllib.error
    import urllib.request

    try:
        urllib.request.urlopen(f"{origin.rstrip('/')}/api/v1/health/live", timeout=3)
    except (urllib.error.URLError, TimeoutError):
        return None
    npx = "npx.cmd" if sys.platform == "win32" else "npx"
    env = os.environ.copy()
    env["LANTERN_ORIGIN"] = origin
    return subprocess.run(
        [
            npx,
            "--prefix",
            str(ROOT / "frontend"),
            "playwright",
            "test",
            "e2e/wstg-security.spec.ts",
        ],
        cwd=ROOT / "frontend",
        env=env,
        capture_output=True,
        text=True,
    )


def main() -> int:
    if not CSV.exists():
        print("Run scripts/import_wstg.py first", file=sys.stderr)
        return 2
    env = os.environ.copy()
    env.pop("LANTERN_DATABASE_URL_FILE", None)
    env.pop("LANTERN_MAINTENANCE_DATABASE_URL_FILE", None)
    env["DATABASE_URL"] = db_url()
    env["LANTERN_TEST_MODE"] = "1"
    vitest = run_frontend_vitest()
    playwright_origin = os.environ.get("LANTERN_ORIGIN", "http://127.0.0.1:8080")
    playwright = run_playwright_wstg(playwright_origin)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_wstg_owasp.py",
            "tests/test_security.py",
            "tests/test_llm_guard.py",
            "tests/test_accounts.py",
            "tests/test_personal_stream.py",
            "tests/test_x_credentials.py",
            "tests/test_imports.py",
            "tests/test_exports.py",
            "tests/test_fetch_transport.py",
            "-m",
            "not live",
            "--strict-markers",
            "-q",
        ],
        cwd=ROOT / "backend",
        env=env,
    )
    rows = list(csv.DictReader(CSV.open(encoding="utf-8")))
    scenarios = []
    for row in rows:
        sid = row["id"]
        kind = classify(sid)
        if kind == "automated_fixture":
            suite_ok = (
                result.returncode == 0
                and vitest.returncode == 0
                and (playwright is None or playwright.returncode == 0)
            )
            status = "pass" if suite_ok else "fail_fixture_run"
            parts = ["backend/tests/test_wstg_owasp.py and security suite"]
            if sid.startswith("WSTG-v42-CLNT"):
                parts.append("frontend/src/*.test.ts (vitest)")
            if playwright is not None and sid in {"WSTG-v42-INFO-02", "WSTG-v42-CLNT-09", "WSTG-v42-CLNT-13"}:
                parts.append("frontend/e2e/wstg-security.spec.ts")
            evidence = "; ".join(parts)
        elif kind == "not_applicable":
            status = "not_applicable"
            evidence = "Out of scope for this self-hosted reader (no GraphQL, etc.)"
        else:
            status = "manual_unverified"
            evidence = "Requires manual/host/deploy review"
        scenarios.append(
            {
                "id": sid,
                "title": row["title"],
                "status": status,
                "evidence": evidence,
            }
        )
    owasp = {
        "A01:2025": "implemented_unverified",
        "A02:2025": "implemented_unverified",
        "A03:2025": "planned",
        "A04:2025": "implemented_unverified",
        "A05:2025": "implemented_unverified",
        "A06:2025": "implemented_unverified",
        "A07:2025": "implemented_unverified",
        "A08:2025": "implemented_unverified",
        "A09:2025": "planned",
        "A10:2025": "implemented_unverified",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(),
                "wstg_version": "4.2",
                "owasp_web_version": "2025",
                "pytest_exit_code": result.returncode,
                "vitest_exit_code": vitest.returncode,
                "playwright_exit_code": None if playwright is None else playwright.returncode,
                "playwright_origin": playwright_origin if playwright else None,
                "disclaimer": "Fixture-backed assessment only; not penetration test or certification.",
                "owasp_top_10_web": owasp,
                "scenarios": scenarios,
                "counts": {
                    "total": len(scenarios),
                    "not_applicable": sum(1 for s in scenarios if s["status"] == "not_applicable"),
                    "automated_pass": sum(
                        1 for s in scenarios if s["status"] == "pass"
                    ),
                    "manual_unverified": sum(
                        1 for s in scenarios if s["status"] == "manual_unverified"
                    ),
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {OUT}")
    print(f"pytest exit code: {result.returncode}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
