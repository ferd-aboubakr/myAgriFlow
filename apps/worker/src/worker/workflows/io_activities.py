"""Side-effecting activities for fieldnode-loop.

Everything here does I/O (env vars, UUIDs, HTTP, the Mistral API) and runs
outside workflow replay. The workflow module stays pure orchestration.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import timedelta

import httpx

import mistralai.workflows as workflows
from mistralai.workflows.client import get_mistral_client
from mistralai.workflows.core.auth import RunAs


def _norm_page_id(value: str) -> str:
    """Accept a raw Notion UUID or a pasted app.notion.com URL and return the UUID."""
    m = re.search(
        r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32})",
        value or "",
    )
    return m.group(1) if m else (value or "").strip()


@workflows.activity(start_to_close_timeout=timedelta(minutes=2))
async def resolve_config() -> dict:
    return {
        "model": os.environ.get("LOOP_MODEL", "mistral-large-latest").strip().replace("_", "-"),
        "context_page_id": _norm_page_id(os.environ.get("NOTION_CONTEXT_PAGE_ID", "")),
        "log_page_id": _norm_page_id(os.environ.get("NOTION_LOG_PAGE_ID", "")),
        "dashboard_url": os.environ.get("DASHBOARD_URL", "").rstrip("/"),
    }


@workflows.activity(start_to_close_timeout=timedelta(minutes=1))
async def new_run_id(cmd: str) -> str:
    return f"{cmd}-{uuid.uuid4().hex[:8]}"


def _block_text(block: object) -> str:
    """Extract text from one content chunk (str, dict, or SDK chunk model)."""
    if block is None:
        return ""
    if isinstance(block, str):
        return block
    # SDK chunk models (TextChunk, ThinkChunk, ...) expose .text / .thinking attrs
    text = getattr(block, "text", None)
    if isinstance(text, str):
        return text
    if isinstance(block, dict):
        t = block.get("text")
        if isinstance(t, str):
            return t
    thinking = getattr(block, "thinking", None)
    if thinking is None and isinstance(block, dict):
        thinking = block.get("thinking")
    if isinstance(thinking, (list, tuple)):
        return "\n".join(p for p in (_block_text(t) for t in thinking) if p)
    if isinstance(thinking, str):
        return thinking
    return ""


def _content_to_str(content: object) -> str:
    """Coerce a chat content payload (str, list of chunks, or single chunk) to plain text.

    The SDK returns content as a list of chunk models (TextChunk/ThinkChunk), not
    dicts; Temporal validates activity returns against the str hint, so this
    must always produce a str.
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        return "\n".join(p for p in (_block_text(b) for b in content) if p)
    return _block_text(content) or str(content)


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
    return _content_to_str(response.choices[0].message.content)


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
    if not re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32}", page_id):
        return f"skipped: page id is not a Notion UUID (len={len(page_id)}, head={page_id[:8]!r})"
    url = f"https://api.notion.com/v1/blocks/{page_id}/children"
    headers = {
        "Authorization": f"Bearer {token}",
        "Notion-Version": "2026-12-01",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=60, trust_env=False) as http:
            resp = await http.patch(url, headers=headers, json={"children": _markdown_to_blocks(markdown)})
            resp.raise_for_status()
        return "ok"
    except httpx.HTTPStatusError as exc:
        return f"failed: HTTP {exc.response.status_code} url={url} {exc.response.text[:200]}"
    except Exception as exc:  # never fail the run because the log write failed
        return f"failed: {type(exc).__name__}"


@workflows.activity(start_to_close_timeout=timedelta(minutes=3))
async def push_run_record(run: dict, dashboard_url: str) -> str:
    if not dashboard_url:
        return "skipped: DASHBOARD_URL not set"
    try:
        async with httpx.AsyncClient(timeout=30, trust_env=False) as http:
            resp = await http.post(f"{dashboard_url}/api/runs", json=run)
        return "ok" if resp.status_code < 400 else f"failed: HTTP {resp.status_code}"
    except Exception as exc:
        return f"failed: {type(exc).__name__}"
