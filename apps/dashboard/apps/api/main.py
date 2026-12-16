"""FieldNode agent dashboard API.

Serves the run log collected from the fieldnode-loop workflow
(POST /api/runs) plus a router control channel (POST /api/commands).
Storage is a JSON file so the app works without a database module.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path

from fastapi import Body, FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="fieldnode-dashboard")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

RUNS = Path(__file__).parent / "runs.json"


def _load() -> dict:
    if RUNS.exists():
        return json.loads(RUNS.read_text())
    return {"runs": [], "commands": []}


def _save(data: dict) -> None:
    RUNS.write_text(json.dumps(data, indent=2))


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/runs")
def get_runs():
    return _load()


@app.post("/api/runs")
def append_run(run: dict = Body(...)):
    data = _load()
    run.setdefault("timestamp", _now())
    data["runs"].append(run)
    _save(data)
    return {"ok": True, "count": len(data["runs"])}


@app.post("/api/commands")
def post_command(cmd: dict = Body(...)):
    data = _load()
    cmd.setdefault("timestamp", _now())
    cmd.setdefault("status", "pending")
    data["commands"].append(cmd)
    _save(data)
    return {"ok": True}


@app.get("/api/commands/pending")
def pending_commands():
    return [c for c in _load()["commands"] if c.get("status") == "pending"]


@app.post("/api/commands/{index}/ack")
def ack_command(index: int):
    data = _load()
    if 0 <= index < len(data["commands"]):
        data["commands"][index]["status"] = "acknowledged"
        _save(data)
        return {"ok": True}
    return {"ok": False, "error": "index out of range"}
