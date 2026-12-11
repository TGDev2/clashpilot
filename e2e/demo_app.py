"""The ClashPilot application on the fictional village of `e2e/fixtures`, for visual proofs.

`create_app()` builds the application from the environment (`Settings.from_env()`), then, when the
data folder holds no village yet, loads the fixtures through the API (pack, activation, export,
manual input, schedule) and computes a plan with the `rollout` engine. Every HTML answer carries a
script that makes that village the current one in the browser (`localStorage`). With
`CLASHPILOT_DEMO_FAIL_MANUAL=1` the read of the manual input answers a 500.

Nothing here deletes anything: `scripts/demo.mjs` gives each launch a new data folder.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app as build_app
from clashpilot.settings import Settings
from clashpilot.storage.db import open_db

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _fixture(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return data


def _village_ids(app: FastAPI) -> list[str]:
    with open_db(app.state.settings.data_dir) as connection:
        return [row[0] for row in connection.execute("SELECT village_id FROM villages")]


def _load(app: FastAPI) -> str:
    """Load the fictional village through the routes and plan it; return its id."""
    existing = _village_ids(app)
    if existing:
        return existing[0]
    now = int(time.time())
    client = TestClient(app)
    pack = _fixture("pack.json")
    exported = {**_fixture("export.json"), "timestamp": now - 60}
    village = str(exported["tag"]).lstrip("#")
    manual = _fixture("manual.json")
    for resource in manual.get("resources", {}).values():
        resource["as_of"] = now - 60
    steps = [
        client.post("/api/gamedata/packs", json=pack),
        client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"),
        client.post(
            "/api/villages/import",
            content=json.dumps(exported),
            headers={"content-type": "application/json"},
        ),
        client.put(f"/api/villages/{village}/manual", json=manual),
        client.put(f"/api/villages/{village}/schedule", json=_fixture("schedule.json")),
        client.post(f"/api/villages/{village}/plans", json={"engine": "rollout"}),
    ]
    for answer in steps:
        if not answer.is_success:
            raise RuntimeError(f"demo data not loaded: {answer.request.url} -> {answer.text}")
    return village


def create_app() -> FastAPI:
    app = build_app(Settings.from_env())
    fail_manual = os.environ.get("CLASHPILOT_DEMO_FAIL_MANUAL") == "1"
    current: dict[str, str] = {}

    @app.middleware("http")
    async def demo(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        if fail_manual and request.method == "GET" and path.endswith("/manual"):
            detail = {
                "code": "demo_manual_failure",
                "message": "Lecture de la saisie manuelle en échec (démo).",
            }
            return JSONResponse({"detail": detail}, status_code=500)
        response = await call_next(request)
        if not response.headers.get("content-type", "").startswith("text/html"):
            return response
        chunks = [chunk async for chunk in response.body_iterator]  # type: ignore[attr-defined]
        html = b"".join(c if isinstance(c, bytes) else c.encode() for c in chunks).decode("utf-8")
        village = json.dumps(current["id"])
        script = f'<script>localStorage.setItem("clashpilot.village", {village})</script>'
        html = html.replace("<head>", f"<head>{script}", 1)
        headers = {
            k: v
            for k, v in response.headers.items()
            if k.lower() not in {"content-length", "content-type"}
        }
        return Response(
            html, status_code=response.status_code, headers=headers, media_type="text/html"
        )

    current["id"] = _load(app)
    return app
