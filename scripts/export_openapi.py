"""Write the API contract, `openapi.json`, from the FastAPI app.

Usage: python scripts/export_openapi.py [--check]

The frontend generates its typed client from this file, so it is versioned and
must always match the code. With `--check` nothing is written: it exits 1 when the
file is missing or out of date (run `just openapi` to refresh it).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from mi_conjunto.main import create_app

CONTRACT = Path(__file__).resolve().parent.parent / "openapi.json"


def render() -> str:
    return json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n"


def main(arguments: list[str]) -> int:
    expected = render()
    if "--check" in arguments:
        current = CONTRACT.read_text(encoding="utf-8") if CONTRACT.is_file() else ""
        if current != expected:
            print("openapi.json is out of date: run `just openapi`")
            return 1
        return 0
    CONTRACT.write_text(expected, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
