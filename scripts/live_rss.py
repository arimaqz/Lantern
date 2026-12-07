"""Opt-in public RSS live checks; records metadata only, never article bodies."""
import json
import os
from pathlib import Path

from lantern.db.schema import now
from lantern.domain.content import PolicyError
from lantern.ingestion.fetch import fetch
from lantern.ingestion.rss import parse

if os.getenv("LANTERN_LIVE_TESTS") != "1":
    raise SystemExit("Set LANTERN_LIVE_TESTS=1 to opt in")
targets = {
    "CISA advisories":"https://www.cisa.gov/cybersecurity-advisories/all.xml",
    "Krebs on Security":"https://krebsonsecurity.com/feed/",
    "CISA alerts":"https://www.cisa.gov/cybersecurity-advisories/alerts.xml",
    "Schneier on Security":"https://www.schneier.com/blog/atom.xml",
    "CERT-EU advisories":"https://cert.europa.eu/publications/security-advisories-rss",
    "Microsoft MSRC":"https://api.msrc.microsoft.com/update-guide/rss",
}
results = []
for name, url in targets.items():
    result = {"source":name,"url":url,"checked_at":now().isoformat(),"status":"inconclusive"}
    try:
        response = fetch(url)
        result["http_status"] = response.status
        if response.status == 200:
            entries = parse(response.body)
            result.update(status="pass", entries=len(entries), all_original_urls_present=all(e.url for e in entries))
        else:
            result["reason"] = f"upstream_{response.status}"
    except (OSError, TimeoutError, PolicyError) as exc:
        result["reason"] = str(exc) if isinstance(exc,PolicyError) else type(exc).__name__
    results.append(result)
    print(f"{name}: {result['status']} ({result.get('entries',result.get('reason'))})")
target = Path(__file__).resolve().parents[1] / ".local" / "security" / "live-rss.json"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps(results, indent=2))

