from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.core.agents import AgentScopeRuntime, ModelError
from backend.app.core.schemas import TokenUsage, UsageRecord
from backend.app.core.store import SessionStore
from backend.app.core.usage import UsageRecorder, normalize_usage, summarize_usage
from backend.app.tests.helpers import run_job, wait_job

HEADERS = {"Authorization": "Bearer test-token"}


def _usage(input_tokens: int, output_tokens: int, cache_hit: int = 0) -> TokenUsage:
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_hit_tokens=cache_hit,
        cache_miss_tokens=input_tokens - cache_hit,
        model="deepseek-v4-pro",
    )


def test_recorder_persists_every_call_and_summarizes(
    tmp_path: Path, caplog
):
    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="一个关于雾港的故事")
    recorder = UsageRecorder(store, model="deepseek-v4-pro")
    caplog.set_level(logging.INFO, logger="novel_writer.usage")

    first, _ = recorder.record(
        session_id=state.id,
        job_id="job-1",
        stage="overview",
        purpose="故事梗概",
        usage=_usage(1000, 200, cache_hit=600),
        duration_ms=1200,
    )
    second, summary = recorder.record(
        session_id=state.id,
        job_id="job-2",
        stage="characters",
        purpose="人物设计",
        usage=_usage(2000, 300),
        duration_ms=800,
    )

    assert first.created_at and first.id.startswith("usage-")
    assert summary.calls == 2
    assert summary.input_tokens == 3000
    assert summary.output_tokens == 500
    assert summary.total_tokens == 3500
    assert summary.cache_hit_tokens == 600
    assert summary.cache_miss_tokens == 2400
    assert summary.cache_hit_rate == 0.2
    assert summary.duration_ms == 2000
    assert [row.stage for row in summary.by_stage] == ["overview", "characters"]
    assert summary.by_stage[0].cache_hit_rate == 0.6

    report = recorder.report(state.id)
    assert [call.id for call in report.calls] == [second.id, first.id]
    assert len(store.load_usage(state.id)) == 2
    assert (store.session_dir(state.id) / "usage.jsonl").is_file()

    messages = [record.getMessage() for record in caplog.records]
    assert any("llm_call" in message and "input_tokens=2000" in message for message in messages)
    assert any("session_total_tokens=3500" in message for message in messages)


def test_usage_summary_handles_unknown_stage_and_empty_ledger():
    empty = summarize_usage("s-20260101-000000-abcdef", [])
    assert empty.calls == 0
    assert empty.total_tokens == 0
    assert empty.cache_hit_rate == 0
    assert empty.by_stage == []
    assert empty.updated_at == ""

    record = UsageRecord(
        id="usage-1",
        session_id="s-20260101-000000-abcdef",
        stage="",
        input_tokens=10,
        output_tokens=5,
        cache_hit_tokens=5,
    )
    summary = summarize_usage("s-20260101-000000-abcdef", [record])
    assert summary.by_stage[0].stage == "other"
    assert summary.cache_hit_rate == 0.5


def test_usage_normalization_clamps_cache_hits():
    normalized = normalize_usage(
        TokenUsage(input_tokens=100, output_tokens=20, cache_hit_tokens=150)
    )
    assert normalized.cache_hit_tokens == 100
    assert normalized.cache_miss_tokens == 0


def test_runtime_maps_provider_usage_into_token_usage():
    runtime = AgentScopeRuntime(Settings(model_id="deepseek-v4-pro"))
    captured: list[TokenUsage] = []
    message = SimpleNamespace(
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=240,
            cache_input_tokens=750,
        )
    )
    runtime._report_usage(message, captured.append)

    assert len(captured) == 1
    usage = captured[0]
    assert usage.input_tokens == 1000
    assert usage.output_tokens == 240
    assert usage.cache_hit_tokens == 750
    assert usage.cache_miss_tokens == 250
    assert usage.estimated is False
    assert usage.model == "deepseek-v4-pro"

    runtime._report_usage(SimpleNamespace(usage=None), captured.append)
    assert len(captured) == 1


def test_usage_api_exposes_fake_model_ledger(client: TestClient):
    response = client.post(
        "/api/sessions",
        headers=HEADERS,
        json={"seed": "一个灯塔看守人收到未来来信的悬疑故事"},
    )
    assert response.status_code == 201, response.text
    sid = response.json()["state"]["id"]

    run_job(
        client,
        sid,
        "POST",
        f"/api/sessions/{sid}/intake",
        json={"message": "冷峻的悬疑故事，八章，成年读者。"},
    )

    response = client.get(f"/api/sessions/{sid}/usage", headers=HEADERS)
    assert response.status_code == 200, response.text
    payload = response.json()
    summary = payload["summary"]
    assert summary["calls"] >= 1
    assert summary["input_tokens"] > 0
    assert summary["output_tokens"] > 0
    assert summary["total_tokens"] > 0
    assert summary["estimated_calls"] == summary["calls"]
    assert summary["model"] == "fake"
    assert summary["by_stage"][0]["stage"] == "ideas"

    newest = payload["calls"][0]
    assert newest["stage"] == "ideas"
    assert newest["purpose"] == "需求梳理"
    assert newest["estimated"] is True
    assert newest["cache_hit_rate"] == 0.0


def test_failed_structured_call_keeps_the_usage_it_consumed(client: TestClient):
    response = client.post(
        "/api/sessions", headers=HEADERS, json={"seed": "一位失忆的修补匠"}
    )
    sid = response.json()["state"]["id"]
    runtime = client.app.state.services.runtime

    async def broken(*args, **kwargs):
        kwargs["on_usage"](
            TokenUsage(
                input_tokens=400,
                output_tokens=60,
                cache_hit_tokens=150,
                cache_miss_tokens=250,
                model="deepseek-v4-pro",
            )
        )
        raise ModelError("结构化结果校验失败")

    runtime.structured = broken
    started = client.post(
        f"/api/sessions/{sid}/intake",
        headers=HEADERS,
        json={"message": "先试试这个方向"},
    )
    assert started.status_code == 202, started.text
    job = wait_job(client, sid, started.json()["job"]["id"])
    assert job["status"] == "failed"

    usage = client.get(f"/api/sessions/{sid}/usage", headers=HEADERS).json()
    assert usage["summary"]["calls"] == 1
    assert usage["summary"]["input_tokens"] == 400
    assert usage["summary"]["output_tokens"] == 60
    assert usage["summary"]["cache_hit_tokens"] == 150
    assert usage["summary"]["cache_hit_rate"] == 0.375
    assert usage["calls"][0]["purpose"] == "需求梳理"


def test_new_project_has_an_empty_ledger(client: TestClient):
    response = client.post(
        "/api/sessions", headers=HEADERS, json={"seed": "一桩没有尸体的命案"}
    )
    sid = response.json()["state"]["id"]
    response = client.get(f"/api/sessions/{sid}/usage", headers=HEADERS)
    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]["calls"] == 0
    assert payload["summary"]["total_tokens"] == 0
    assert payload["calls"] == []


def test_event_snapshot_carries_the_usage_ledger(client: TestClient):
    response = client.post(
        "/api/sessions", headers=HEADERS, json={"seed": "一场没有赢家的审判"}
    )
    sid = response.json()["state"]["id"]
    with client.stream(
        "GET", f"/api/sessions/{sid}/events", headers=HEADERS
    ) as stream:
        assert stream.status_code == 200
        for line in stream.iter_lines():
            if not line.startswith("data: "):
                continue
            snapshot = json.loads(line[6:])
            assert snapshot["usage"]["summary"]["calls"] == 0
            assert snapshot["usage"]["calls"] == []
            break


def test_usage_rejects_unknown_project(client: TestClient):
    response = client.get(
        "/api/sessions/s-20260101-000000-abcdef/usage", headers=HEADERS
    )
    assert response.status_code == 404
