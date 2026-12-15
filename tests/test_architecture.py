"""Architecture rules from the root CLAUDE.md, enforced by reading the imports.

It does not run the code: it walks each file's syntax tree. A forbidden
dependency therefore breaks `just check` even if nobody has used it yet.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT_PACKAGE = "mi_conjunto"
PACKAGE = Path(__file__).resolve().parent.parent / "src" / ROOT_PACKAGE

# A module may only import from modules in lower levels, so there are no cycles.
# The root CLAUDE.md fixes that the last level uses the others and never the other way
# round; the order among levels 0 to 4 is a proposal and can be adjusted here.
LEVELS: tuple[frozenset[str], ...] = (
    frozenset({"shared"}),
    frozenset({"identity"}),
    frozenset({"communities"}),
    frozenset({"residents"}),
    frozenset({"account_status", "notifications"}),
    frozenset({"assemblies", "lottery", "reservations", "gatehouse", "service_requests"}),
)
LEVEL = {module: level for level, group in enumerate(LEVELS) for module in group}
MODULES = sorted(LEVEL)

INFRASTRUCTURE = frozenset(
    {"alembic", "boto3", "botocore", "fastapi", "httpx", "psycopg", "sqlalchemy", "starlette"}
)
FORBIDDEN_LAYERS = {
    "domain": ("application", "adapters", "routes"),
    "application": ("adapters", "routes"),
}
SYSTEM_TIME = frozenset({"now", "today", "utcnow"})
PARTS = ("CLAUDE.md", "__init__.py", "api.py", "domain", "application", "adapters")


def _imports(file: Path, tree: ast.AST) -> Iterator[str]:
    package = file.relative_to(PACKAGE.parent).with_suffix("").parts[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            base = list(package[: len(package) - (node.level - 1)]) if node.level else []
            origin = ".".join([*base, *(node.module.split(".") if node.module else [])])
            for alias in node.names:
                yield f"{origin}.{alias.name}"


def violations(module: str) -> list[str]:  # noqa: C901 - debt from before C90 (2026-12-15)
    found: list[str] = []
    for file in sorted((PACKAGE / module).rglob("*.py")):
        relative = file.relative_to(PACKAGE).as_posix()
        layer = file.relative_to(PACKAGE / module).parts[0]
        tree = ast.parse(file.read_text(encoding="utf-8"))

        for name in _imports(file, tree):
            parts = name.split(".")
            if layer == "domain" and parts[0] in INFRASTRUCTURE:
                found.append(f"{relative}: the domain imports infrastructure ({name})")
            if parts[0] != ROOT_PACKAGE or len(parts) < 2:
                continue
            other = parts[1]
            if other == module:
                if len(parts) > 2 and parts[2] in FORBIDDEN_LAYERS.get(layer, ()):
                    found.append(f"{relative}: {layer} imports from {parts[2]} ({name})")
            elif other not in LEVEL:
                found.append(f"{relative}: imports something that is not a module ({name})")
            elif len(parts) < 3 or parts[2] != "api":
                found.append(f"{relative}: imports from {other} bypassing its api.py ({name})")
            elif LEVEL[other] >= LEVEL[module]:
                found.append(f"{relative}: {module} must not depend on {other} ({name})")

        if layer == "domain":
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in SYSTEM_TIME
                ):
                    found.append(
                        f"{relative}:{node.lineno}: the domain asks the system for the time "
                        f"(.{node.func.attr}); use the Clock port"
                    )
    return found


def test_modules_on_disk_are_the_declared_ones() -> None:
    on_disk = sorted(p.name for p in PACKAGE.iterdir() if (p / "__init__.py").is_file())
    assert on_disk == MODULES


@pytest.mark.parametrize("module", MODULES)
def test_every_module_has_its_structure(module: str) -> None:
    missing = [part for part in PARTS if not (PACKAGE / module / part).exists()]
    assert missing == []


@pytest.mark.parametrize("module", MODULES)
def test_every_module_follows_the_import_rules(module: str) -> None:
    assert violations(module) == []


# Setting another community's context outside a request is a cross-community read: each use
# is an approved decision, and this is the list (M8.2b: the activation walks the communities;
# M8.2c: `CommunityAccess` sets the community of a request after checking the membership).
IN_COMMUNITY_USERS = frozenset(
    {
        "residents/adapters/reactions.py",
        "residents/adapters/access.py",
        "residents/adapters/jobs.py",
        # M10: the job that queues the pending gate log again (approved 2026-12-09).
        "gatehouse/adapters/requeue_gate_events.py",
    }
)


def in_community_users() -> set[str]:
    users: set[str] = set()
    for file in PACKAGE.rglob("*.py"):
        relative = file.relative_to(PACKAGE).as_posix()
        if relative.startswith("shared/"):
            continue
        tree = ast.parse(file.read_text(encoding="utf-8"))
        by_import = any(name.endswith(".in_community") for name in _imports(file, tree))
        # `from mi_conjunto.shared import api as shared_api; shared_api.in_community(...)`
        by_attribute = any(
            isinstance(node, ast.Attribute) and node.attr == "in_community"
            for node in ast.walk(tree)
        )
        if by_import or by_attribute:
            users.add(relative)
    return users


def test_only_the_approved_callers_walk_communities() -> None:
    assert in_community_users() == IN_COMMUNITY_USERS
