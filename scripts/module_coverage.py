"""Module-by-module coverage: fails if any module drops below the threshold.

Usage: python scripts/module_coverage.py [module]

The threshold is measured per module rather than as a global average, so a
well-tested module cannot hide another one that has no tests.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

THRESHOLD = 90
ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "mi_conjunto"
NO_TESTS_COLLECTED = 5  # pytest exit code when it collects no tests


def modules() -> list[str]:
    return sorted(p.name for p in PACKAGE.iterdir() if (p / "__init__.py").is_file())


def main(arguments: list[str]) -> int:
    known = modules()
    requested = arguments or known
    unknown = [m for m in requested if m not in known]
    if unknown:
        print(f"Unknown module: {', '.join(unknown)}. Available: {', '.join(known)}")
        return 2

    paths = [f"tests/{m}" for m in arguments] or ["tests"]
    tests = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-W",
            "error::DeprecationWarning",
            "--cov",
            "--cov-report=",
            *paths,
        ],
        cwd=ROOT,
        check=False,
    )
    # Having no tests is not an automatic pass: the coverage report below decides.
    if tests.returncode not in (0, NO_TESTS_COLLECTED):
        return tests.returncode

    below: list[str] = []
    for module in requested:
        print(f"\n== {module} ==", flush=True)
        base = f"src/mi_conjunto/{module}"
        report = subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "report",
                f"--include={base}/*,{base}/**/*",
                f"--fail-under={THRESHOLD}",
                "--show-missing",
            ],
            cwd=ROOT,
            check=False,
        )
        if report.returncode != 0:
            below.append(module)

    if below:
        print(f"\nBelow {THRESHOLD} %: {', '.join(below)}")
        return 1
    print(f"\nEvery measured module is at {THRESHOLD} % or above.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
