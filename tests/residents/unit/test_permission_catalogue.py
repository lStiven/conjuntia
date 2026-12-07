"""Every permission a module's `CLAUDE.md` lists is a staff permission of the catalogue or a
unit capability of the matrix, so the documents cannot drift from what the code knows."""

from __future__ import annotations

import re
from pathlib import Path

from mi_conjunto.residents.domain.capabilities import Capability
from mi_conjunto.residents.domain.permissions import Permission

SOURCE = Path(__file__).parents[3] / "src" / "mi_conjunto"
LINE = re.compile(r"^- \*\*Permissions:\*\*(.*)$", re.MULTILINE)
NAME = re.compile(r"`([a-z_]+\.[a-z_]+)`")


def listed() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for document in sorted(SOURCE.glob("*/CLAUDE.md")):
        match = LINE.search(document.read_text(encoding="utf-8"))
        if match:
            found[document.parent.name] = set(NAME.findall(match.group(1)))
    return found


def test_the_documents_list_permissions_and_all_are_known() -> None:
    known = {p.value for p in Permission} | {c.value for c in Capability}
    documents = listed()
    assert {"residents", "communities", "reservations"} <= documents.keys()
    unknown = {module: names - known for module, names in documents.items() if names - known}
    assert unknown == {}


def test_every_staff_permission_is_listed_by_the_module_that_uses_it() -> None:
    listed_somewhere = {name for names in listed().values() for name in names}
    assert {p.value for p in Permission} <= listed_somewhere
