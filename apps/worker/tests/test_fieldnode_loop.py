"""Local tests: mock every side-effecting activity, keep orchestration real."""

import pytest
from mistralai.workflows.testing import create_test_worker

from worker.workflows.fieldnode_loop import FieldNodeLoopWorkflow

CONFIG = {
    "model": "test-model",
    "context_page_id": "ctx",
    "log_page_id": "",
    "dashboard_url": "",
}


async def resolve_config() -> dict:
    return CONFIG


async def new_run_id(cmd: str) -> str:
    return f"{cmd}-testtest"


async def call_agent(system_prompt: str, user_message: str, model: str) -> str:
    if "health check" in system_prompt.lower():
        return "OK"
    if "router agent" in system_prompt.lower():
        return "## Objective\nDo the thing.\n## Next actions\n1. act"
    return 'scores ok\nVERDICT: {"approved": true, "scores": {"C1": "pass"}, "summary": "fine"}'


async def notion_append_blocks(page_id: str, markdown: str) -> str:
    return "ok"


async def push_run_record(run: dict, dashboard_url: str) -> str:
    return "skipped: DASHBOARD_URL not set"


@pytest.mark.asyncio
async def test_health_check(temporal_env) -> None:
    async with create_test_worker(
        temporal_env,
        workflows=[FieldNodeLoopWorkflow],
        activities=[resolve_config, new_run_id, call_agent, notion_append_blocks, push_run_record],
    ):
        result = await temporal_env.client.execute_workflow(
            "fieldnode-loop", {"cmd": "health-check"}, id="test-health"
        )
    assert result is not None


@pytest.mark.asyncio
async def test_run_loop_approves(temporal_env) -> None:
    async with create_test_worker(
        temporal_env,
        workflows=[FieldNodeLoopWorkflow],
        activities=[resolve_config, new_run_id, call_agent, notion_append_blocks, push_run_record],
    ):
        result = await temporal_env.client.execute_workflow(
            "fieldnode-loop", {"cmd": "run-loop", "run_label": "test"}, id="test-loop"
        )
    assert result is not None
