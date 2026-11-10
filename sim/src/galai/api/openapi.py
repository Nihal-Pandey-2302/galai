"""Write the OpenAPI JSON the web types its client from: web/src/api/openapi.json."""

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[4] / "web" / "src" / "api" / "openapi.json"


def build() -> dict:
    from .app import create_app
    return create_app("sqlite://", seed=False).openapi()


def main(path: str | None = None) -> None:
    out = Path(path) if path else OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build(), indent=1, sort_keys=False) + "\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
