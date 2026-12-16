"""fieldnode-loop: router agent + validator agent in a bounded loop.

Orchestration is deterministic; every side effect (LLM call, Notion write,
dashboard push) lives in an activity, so a crashed worker resumes mid-run.
Optional integrations (Notion log, dashboard) degrade to "skipped" when their
env config is absent, so a run never hard-fails on missing secrets.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import timedelta
from typing import Literal

import httpx
from pydantic import BaseModel, Field

import mistralai.workflows as workflows
from mistralai.workflows.client import get_mistral_client
from mistralai.workflows.core.auth import RunAs

from worker.workflows.prompts import ROUTER_SYSTEM_PROMPT, VALIDATOR_SYSTEM_PROMPT


class LoopInput(BaseModel):
    cmd: Literal["run-loop", "validate-only", "health-check"] = "run-loop"
    run_label: str = ""
    max_loops: int = Field(default=2, ge=1, le=5)
    context_page_id: str = ""  # optional override of NOTION_CONTEXT_PAGE_ID


class LoopResult(BaseModel):
    run_id: str
    cmd: str
    status: str
    loops_used: int
    approved: bool
    summary: str
    validator_verdict: dict
    notion_log: str = ""
    dashboard_push: str = ""


@workflows.activity(start_to_close_timeout=timedelta(minutes=2))
async def resolve_config() -> dict:
    return {
        "model": os.environ.get("LOOP_MODEL", "mistral-large-latest"),
        "context_page_id": os.environ.get("NOTION_CONTEXT_PAGE_ID", ""),
        "log_page_id": os.environ.get("NOTION_LOG_PAGE_ID", ""),
        "dashboard_url": os.environ.get("DASHBOARD_URL", "").rstrip("/"),
    }


@workflows.activity(start_to_close_timeout=timedelta(minutes=1))
async def new_run_id(cmd: str) -> str:
    return f"{cmd}-{uuid.uuid4().hex[:8]}"


@workflows.activity(start_to_close_timeout=timedelta(minutes=15))
async def call_agent(system_prompt: str, user_message: str, model: str) -> str:
    """One LLM call, made as the deployment service account."""
    client = get_mistral_client(run_as=RunAs.DEPLOYMENT)
    response = await client.chat.complete_async(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
    )
    return response.choices[0].message.content or ""


def _markdown_to_blocks(markdown: str) -> list[dict]:
    blocks: list[dict] = []
    for line in markdown.split("\n"):
        line = line.rstrip()
        if not line.strip():
            continue
        if line.startswith("### "):
            kind, content = "heading_3", line[4:]
        elif line.startswith("## "):
            kind, content = "heading_2", line[3:]
        elif line.startswith("# "):
            kind, content = "heading_1", line[2:]
        else:
            kind, content = "paragraph", line
        blocks.append({kind: {"rich_text": [{"type": "text", "text": {"content": content[:2000]}}]}})
        if len(blocks) >= 90:
            break
    return blocks


@workflows.activity(start_to_close_timeout=timedelta(minutes=5))
async def notion_append_blocks(page_id: str, markdown: str) -> str:
    token = os.environ.get("NOTION_TOKEN", "")
    if not token or not page_id:
        return "skipped: NOTION_TOKEN or page id not set"
    url = f"https://api.notion.com/v1/blocks/{page_id}/children"
    headers = {
        "Authorization": f"Bearer {token}",
        "Notion-Version": "2022-06-28",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=60) as http:
            resp = await http.post(url, headers=headers, json={"children": _markdown_to_blocks(markdown)})
            resp.raise_for_status()
        return "ok"
    except Exception as exc:  # never fail the run because the log write failed
        return f"failed: {type(exc).__name__}"


@workflows.activity(start_to_close_timeout=timedelta(minutes=3))
async def push_run_record(run: dict, dashboard_url: str) -> str:
    if not dashboard_url:
        return "skipped: DASHBOARD_URL not set"
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            resp = await http.post(f"{dashboard_url}/api/runs", json=run)
        return "ok" if resp.status_code < 400 else f"failed: HTTP {resp.status_code}"
    except Exception as exc:
        return f"failed: {type(exc).__name__}"


_VERDICT_RE = re.compile(r"VERDICT\s*:\s*(\{.*\})", re.DOTALL)


def _parse_verdict(text: str) -> dict:
    match = _VERDICT_RE.search(text)
    if not match:
        return {"approved": False, "reason": "no VERDICT json", "raw_tail": text[-400:]}
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError:
        return {"approved": False, "reason": "verdict json invalid"}
    data.setdefault("approved", False)
    return data


@workflows.workflow.define(name="fieldnode-loop")
class FieldNodeLoopWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: LoopInput) -> LoopResult:
        cfg = await resolve_config()
        run_id = await new_run_id(input.cmd)
        label = input.run_label or run_id

        if input.cmd == "health-check":
            probe = await call_agent("You are a health check.", "Reply with OK", cfg["model"])
            result = LoopResult(
                run_id=run_id,
                cmd=input.cmd,
                status="ok" if probe else "degraded",
                loops_used=0,
                approved=True,
                summary=probe[:200],
                validator_verdict={},
            )
            result.dashboard_push = await push_run_record(
                result.model_dump() | {"run_label": label}, cfg["dashboard_url"]
            )
            return result

        context_page = input.context_page_id or cfg["context_page_id"]
        context = (
            f"Source-of-truth page ID: {context_page or 'not set'}. "
            f"Command: {input.cmd}. Run label: {label}. Max validation loops: {input.max_loops}."
        )

        loops_used = 0
        approved = False
        router_output = ""
        verdict: dict = {}
        for attempt in range(1, input.max_loops + 1):
            loops_used = attempt
            router_output = await call_agent(
                ROUTER_SYSTEM_PROMPT,
                context + f"\nAttempt {attempt}: produce the router output.",
                cfg["model"],
            )
            validator_output = await call_agent(
                VALIDATOR_SYSTEM_PROMPT,
                f"ROUTER OUTPUT TO VALIDATE:\n{router_output}\n\n"
                "Validate against C1-C9 and end with the VERDICT json line.",
                cfg["model"],
            )
            verdict = _parse_verdict(validator_output)
            if verdict.get("approved"):
                approved = True
                break

        status = "approved" if approved else "escalated"
        summary = str(verdict.get("summary") or router_output[-800:])[:2000]
        result = LoopResult(
            run_id=run_id,
            cmd=input.cmd,
            status=status,
            loops_used=loops_used,
            approved=approved,
            summary=summary,
            validator_verdict=verdict,
        )

        if cfg["log_page_id"]:
            log_md = (
                f"## Run {label} ({run_id})\n"
                f"- cmd: {input.cmd}\n- status: {status}\n- loops: {loops_used}/{input.max_loops}\n"
                f"- verdict: {json.dumps(verdict)[:1500]}\n\n"
                f"### Router output (tail)\n{router_output[-1500:]}"
            )
            result.notion_log = await notion_append_blocks(cfg["log_page_id"], log_md)
        result.dashboard_push = await push_run_record(
            result.model_dump() | {"run_label": label}, cfg["dashboard_url"]
        )
        return result
