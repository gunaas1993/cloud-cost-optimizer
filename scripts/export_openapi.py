"""Write docs/openapi.json from the FastAPI app without starting a server (design section 11.3).

Usage, from the repository root: uv run --project backend python scripts/export_openapi.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

OUTPUT = ROOT / "docs" / "openapi.json"


def main() -> None:
    # An in-memory database: building the schema never connects, and no file is created.
    spec = create_app(Settings(database_url="sqlite://")).openapi()
    OUTPUT.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({len(spec['paths'])} paths)")


if __name__ == "__main__":
    main()
