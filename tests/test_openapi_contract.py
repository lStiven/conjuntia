"""The versioned API contract (`openapi.json`) matches the code.

The frontend's typed client is generated from that file, so an endpoint changed
without refreshing it would break the frontend silently. Run `just openapi`.
"""

import runpy
from pathlib import Path

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from mi_conjunto.identity.adapters.web import current_account, platform_administrator
from mi_conjunto.main import ROUTERS, app

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_openapi.py"


def test_openapi_json_is_up_to_date() -> None:
    script = runpy.run_path(str(SCRIPT))
    contract = script["CONTRACT"]
    assert contract.is_file(), "openapi.json is missing: run `just openapi`"
    assert contract.read_text(encoding="utf-8") == script["render"](), (
        "openapi.json is out of date: run `just openapi`"
    )


def _dependency_calls(dependant: Dependant) -> set[object]:
    calls: set[object] = set()
    for sub in dependant.dependencies:
        calls.add(sub.call)
        calls |= _dependency_calls(sub)
    return calls


def test_routes_declare_the_answers_of_their_authentication() -> None:
    """A route that authenticates declares 401, and 403 when it needs a platform
    administrator, so the generated client types those answers instead of missing them."""
    paths = app.openapi()["paths"]
    checked = 0
    for router in ROUTERS:
        for route in router.routes:
            assert isinstance(route, APIRoute)
            calls = _dependency_calls(route.dependant)
            assert route.methods is not None
            for method in route.methods:
                declared = paths[route.path][method.lower()]["responses"]
                if current_account in calls:
                    checked += 1
                    assert "401" in declared, (method, route.path)
                if platform_administrator in calls:
                    assert "403" in declared, (method, route.path)
    assert checked > 0


def test_the_units_csv_endpoints_declare_their_text_csv_body() -> None:
    """The body is read as a stream, not a typed parameter, so it is declared by hand; without
    it the generated client would have no argument for the file."""
    operations = app.openapi()["paths"]["/communities/{community_id}/units"]
    for method in ("post", "patch"):
        body = operations[method]["requestBody"]
        assert body["required"] is True
        assert body["content"] == {"text/csv": {"schema": {"type": "string", "format": "binary"}}}
