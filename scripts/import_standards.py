"""Import official versioned inventories; never mark requirements verified automatically."""
import csv
import hashlib
import json
from pathlib import Path

import httpx

root = Path(__file__).resolve().parents[1] / ".local" / "security"
target = root / "references"
target.mkdir(parents=True, exist_ok=True)
url = "https://raw.githubusercontent.com/OWASP/ASVS/v5.0.0/5.0/docs_en/OWASP_Application_Security_Verification_Standard_5.0.0_en.json"
with httpx.Client(timeout=60, follow_redirects=True) as client:
    response = client.get(url)
    response.raise_for_status()
data = response.json()
if data.get("Version") != "5.0.0":
    raise SystemExit("Unexpected ASVS edition")
(target / "asvs-5.0.0.json").write_bytes(response.content)
rows = []
for category in data["Requirements"]:
    for section in category["Items"]:
        for requirement in section["Items"]:
            rows.append({"id": "v5.0.0-"+requirement["Shortcode"], "level": requirement["L"],
                         "requirement":requirement["Description"], "status":"not assessed",
                         "applicability":"review required", "implementation":"", "test":"", "evidence":""})
with (root / "asvs-5.0.0-matrix.csv").open("w",newline="",encoding="utf-8") as out:
    writer = csv.DictWriter(out, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
(target / "provenance.json").write_text(json.dumps({"url":url,"sha256":hashlib.sha256(response.content).hexdigest(),"requirements":len(rows),"license":"OWASP ASVS CC BY-SA 4.0; see upstream repository"},indent=2))
print(f"Imported {len(rows)} ASVS requirements, all not assessed.")
