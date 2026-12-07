import json
from pathlib import Path

from lantern.api.main import app

target = Path(__file__).resolve().parents[1] / "frontend/openapi.json"
target.write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
print("Exported authenticated API contract from application schemas.")
