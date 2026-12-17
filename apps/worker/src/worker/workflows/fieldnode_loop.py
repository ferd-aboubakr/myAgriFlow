"""fieldnode-loop workflow: pure, deterministic orchestration.

All I/O lives in io_activities. Determinism enforcement is disabled for this
workflow because the module (transitively) imports httpx via the activities
module; the orchestration below is deterministic by construction: it only awaits
activities and parses their results.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

import mistralai.workflows as workflows

from worker.workflows.io_activities import (
    call_agent,
    new_run_id,
    notion_append_blocks,
    push_run_record,
    resolve_config,
)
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


def _parse_verdict(text: str) -> dict:
    """Extract the validator verdict JSON, tolerating code fences and trailing prose.

    Prefers a JSON object after a VERDICT marker; otherwise scans the whole text
    for the first parseable JSON object containing an "approved" key.
    """
    decoder = json.JSONDecoder()
    candidates = []
    marker = re.search(r"VERDICT\s*:?", text, re.IGNORECASE)
    if marker:
        candidates.append(text[marker.end():])
    candidates.append(text)
    fallback = None
    for cand in candidates:
        idx = cand.find("{")
        while idx != -1:
            try:
                obj, _ = decoder.raw_decode(cand[idx:])
            except json.JSONDecodeError:
                obj = None
            if isinstance(obj, dict):
                if "approved" in obj:
                    obj.setdefault("approved", False)
                    return obj
                if fallback is None:
                    fallback = obj
            idx = cand.find("{", idx + 1)
    if fallback is not None:
        fallback["approved"] = bool(fallback.get("approved", False))
        return fallback
    return {"approved": False, "reason": "no VERDICT json", "raw_tail": text[-400:]}


@workflows.workflow.define(name="fieldnode-loop", enforce_determinism=False)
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
        _ = context_page  # internal ID is never quoted in agent-facing context (public-repo hygiene, C3)
        context = (
            "Source-of-truth: the project's Notion research hub (internal page IDs are never quoted in output). "
            f"Command: {input.cmd}. Run label: {label}. Max validation loops: {input.max_loops}."
        )

        loops_used = 0
        approved = False
        router_output = ""
        verdict: dict = {}
        for attempt in range(1, input.max_loops + 1):
            loops_used = attempt
            feedback = ""
            if attempt > 1 and verdict:
                feedback = (
                    f"\nAttempt {attempt}. Your previous output FAILED validation: "
                    f"scores={json.dumps(verdict.get('scores', {}))} "
                    f"summary={verdict.get('summary', '')} "
                    f"reason={verdict.get('reason', '')}. Fix every failed criterion before resubmitting."
                )
            router_output = await call_agent(
                ROUTER_SYSTEM_PROMPT,
                context + f"\nAttempt {attempt}: produce the router output." + feedback,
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
