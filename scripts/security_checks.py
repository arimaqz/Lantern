"""Repository policy checks; does not replace secret/dependency/host scanners."""
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
failures = []
for folder in [root / "backend/src", root / "frontend/src"]:
    for path in folder.rglob("*"):
        if (
            not path.is_file()
            or path.suffix not in {".py", ".ts", ".tsx"}
            or path.name.endswith((".test.ts", ".test.tsx"))
        ):
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in [r"dangerouslySetInnerHTML", r"shell\s*=\s*True", r"verify\s*=\s*False"]:
            if re.search(pattern, text):
                failures.append(f"{path.relative_to(root)}: forbidden {pattern}")
        if path.parent.name == "domain" and re.search(r"(?:from|import) (?:fastapi|sqlalchemy|httpx)", text):
            failures.append(f"{path.name}: domain boundary violation")
if failures:
    raise SystemExit("\n".join(failures))
print("Repository boundary/rendering policy checks passed. External scans assessed separately.")
