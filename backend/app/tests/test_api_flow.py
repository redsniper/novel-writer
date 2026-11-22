from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.tests.helpers import run_job, wait_job

HEADERS = {"Authorization": "Bearer test-token"}


def create_project(client: TestClient) -> str:
    response = client.post(
        "/api/sessions",
        headers=HEADERS,
        json={"seed": "一个灯塔看守人收到未来来信的悬疑故事"},
    )
    assert response.status_code == 201, response.text
    return response.json()["state"]["id"]


def test_auth_required_and_stage_gate(client: TestClient):
    assert client.get("/api/config").status_code == 401
    assert client.get("/api/config", headers=HEADERS).status_code == 200
    sid = create_project(client)
    response = client.post(
        f"/api/sessions/{sid}/stages/overview/generate",
        headers=HEADERS,
        json={"feedback": ""},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "STAGE_LOCKED"


def test_full_pipeline_exports_and_resume(client: TestClient, settings: Settings):
    sid = create_project(client)
    run_job(
        client,
        sid,
        "POST",
        f"/api/sessions/{sid}/intake",
        json={"message": "冷峻的悬疑故事，六章，成年读者。主角是回到海港的女儿。"},
    )
    state = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()["state"]
    assert state["brief"]["chapter_count"] == 6
    assert state["stages"]["ideas"]["status"] == "review"

    assert (
        client.post(
            f"/api/sessions/{sid}/stages/ideas/approve", headers=HEADERS
        ).status_code
        == 200
    )
    for stage in ["overview", "characters", "outline"]:
        run_job(
            client,
            sid,
            "POST",
            f"/api/sessions/{sid}/stages/{stage}/generate",
            json={"feedback": ""},
        )
        response = client.post(
            f"/api/sessions/{sid}/stages/{stage}/approve", headers=HEADERS
        )
        assert response.status_code == 200, response.text

    state = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()["state"]
    assert state["planned_chapters"] == 6
    for number in range(1, 7):
        run_job(
            client,
            sid,
            "POST",
            f"/api/sessions/{sid}/chapters/{number}/generate",
            json={"feedback": ""},
        )
    state = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()["state"]
    assert state["written_chapters"] == 6
    assert state["word_count"] > 6000
    assert (
        client.post(
            f"/api/sessions/{sid}/stages/chapters/approve", headers=HEADERS
        ).status_code
        == 200
    )

    run_job(client, sid, "POST", f"/api/sessions/{sid}/proofread/audit")
    for number in range(1, 7):
        run_job(
            client,
            sid,
            "POST",
            f"/api/sessions/{sid}/chapters/{number}/proofread",
            json={"feedback": ""},
        )
        response = client.post(
            f"/api/sessions/{sid}/chapters/{number}/accept-proof", headers=HEADERS
        )
        assert response.status_code == 200, response.text
        if number == 1:
            again = client.post(
                f"/api/sessions/{sid}/chapters/{number}/accept-proof", headers=HEADERS
            )
            assert again.status_code == 200, again.text
    assert (
        client.post(
            f"/api/sessions/{sid}/stages/proofread/approve", headers=HEADERS
        ).status_code
        == 200
    )

    # Exports are available only after the proofread gate.
    for fmt in ["txt", "pdf", "epub"]:
        response = client.post(
            f"/api/sessions/{sid}/exports", headers=HEADERS, json={"format": fmt}
        )
        assert response.status_code == 200, response.text

    state = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()["state"]
    assert state["stage"] == "publish"
    assert state["stages"]["publish"]["status"] == "review"
    assert len(state["exports"]) == 3
    # Completion requires an explicit confirmation after saving the file.
    approved = client.post(
        f"/api/sessions/{sid}/stages/publish/approve", headers=HEADERS
    )
    assert approved.status_code == 200, approved.text
    state = approved.json()["state"]
    assert state["stages"]["publish"]["status"] == "approved"

    # Download is authenticated and path-safe.
    assert client.get(f"/api/sessions/{sid}/exports/雾港来信.txt").status_code == 401
    download = client.get(f"/api/sessions/{sid}/exports/雾港来信.txt", headers=HEADERS)
    assert download.status_code == 200
    assert "雾港来信" in download.content.decode("utf-8")
    assert (
        client.get(
            f"/api/sessions/{sid}/exports/..%2Fstate.json", headers=HEADERS
        ).status_code
        == 404
    )

    # Wiki projection is complete and linked.
    wiki = client.app.state.services.wiki
    state_model = client.app.state.services.get_state(sid)
    assert wiki.lint(state_model) == []

    # Resume with a fresh process/app sharing the same data directory.
    fresh = create_app(settings)
    with TestClient(fresh) as resumed:
        response = resumed.get(f"/api/sessions/{sid}", headers=HEADERS)
        assert response.status_code == 200
        resumed_state = response.json()["state"]
        assert resumed_state["stage"] == "publish"
        assert resumed_state["word_count"] == state["word_count"]
        sessions = resumed.get("/api/sessions", headers=HEADERS).json()["sessions"]
        assert sessions[0]["complete"] is True


def test_export_blocked_before_proofread(client: TestClient):
    sid = create_project(client)
    response = client.post(
        f"/api/sessions/{sid}/exports", headers=HEADERS, json={"format": "txt"}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "STAGE_LOCKED"


def test_job_conflict(client: TestClient):
    sid = create_project(client)
    runtime = client.app.state.services.runtime
    original = runtime.structured

    async def slow(*args, **kwargs):
        await asyncio.sleep(0.6)
        return await original(*args, **kwargs)

    runtime.structured = slow
    first = client.post(
        f"/api/sessions/{sid}/intake", headers=HEADERS, json={"message": "第一轮消息"}
    )
    assert first.status_code == 202, first.text
    job_id = first.json()["job"]["id"]
    second = client.post(
        f"/api/sessions/{sid}/intake", headers=HEADERS, json={"message": "第二轮消息"}
    )
    assert second.status_code == 409
    assert second.json()["code"] == "JOB_RUNNING"
    job = wait_job(client, sid, job_id)
    assert job["status"] == "succeeded"


def test_job_cancel(client: TestClient):
    sid = create_project(client)
    runtime = client.app.state.services.runtime
    original = runtime.structured

    async def slow(*args, **kwargs):
        await asyncio.sleep(2)
        return await original(*args, **kwargs)

    runtime.structured = slow
    response = client.post(
        f"/api/sessions/{sid}/intake", headers=HEADERS, json={"message": "取消我"}
    )
    job_id = response.json()["job"]["id"]
    cancelled = client.post(f"/api/jobs/{job_id}/cancel", headers=HEADERS)
    assert cancelled.status_code == 200
    assert cancelled.json()["job"]["status"] == "cancelled"
    state = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()["state"]
    assert state["stages"]["ideas"]["status"] in {"ready", "review"}


def test_stale_upstream_artifact_cannot_be_approved(client: TestClient):
    sid = create_project(client)
    run_job(
        client,
        sid,
        "POST",
        f"/api/sessions/{sid}/intake",
        json={"message": "六章悬疑故事，成年读者。"},
    )
    assert (
        client.post(
            f"/api/sessions/{sid}/stages/ideas/approve", headers=HEADERS
        ).status_code
        == 200
    )
    for stage in ["overview", "characters"]:
        run_job(
            client,
            sid,
            "POST",
            f"/api/sessions/{sid}/stages/{stage}/generate",
            json={"feedback": ""},
        )
        assert (
            client.post(
                f"/api/sessions/{sid}/stages/{stage}/approve", headers=HEADERS
            ).status_code
            == 200
        )

    assert (
        client.post(
            f"/api/sessions/{sid}/stages/overview/reopen", headers=HEADERS
        ).status_code
        == 200
    )
    overview = client.get(
        f"/api/sessions/{sid}/artifacts/overview", headers=HEADERS
    ).json()["artifact"]
    overview["logline"] = overview["logline"] + "（修订）"
    saved = client.put(
        f"/api/sessions/{sid}/overview", headers=HEADERS, json={"overview": overview}
    )
    assert saved.status_code == 200, saved.text
    assert (
        client.post(
            f"/api/sessions/{sid}/stages/overview/approve", headers=HEADERS
        ).status_code
        == 200
    )

    stale = client.post(
        f"/api/sessions/{sid}/stages/characters/approve", headers=HEADERS
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "INPUTS_CHANGED"


def test_interrupted_job_is_recoverable(client: TestClient, settings: Settings):
    sid = create_project(client)
    service = client.app.state.services
    store = service.store
    jobs = store.load_jobs(sid)
    assert jobs == []
    from backend.app.config import utc_now
    from backend.app.core.schemas import JobRecord

    store.save_jobs(
        sid,
        [
            JobRecord(
                id="job-stale",
                session_id=sid,
                kind="chapter_generate",
                title="写第 1 章",
                status="running",
                message="正在写",
                started_at=utc_now(),
            )
        ],
    )
    fresh = create_app(settings)
    with TestClient(fresh) as resumed:
        records = resumed.get(f"/api/sessions/{sid}/jobs", headers=HEADERS).json()[
            "jobs"
        ]
        stale = next(item for item in records if item["id"] == "job-stale")
        assert stale["status"] == "interrupted"
        assert "中断" in stale["error"]


def test_generating_stage_is_recovered_as_failed(client: TestClient):
    sid = create_project(client)
    service = client.app.state.services
    state = service.get_state(sid)
    from backend.app.config import utc_now

    state.stages["ideas"].status = "generating"
    state.stages["ideas"].updated_at = utc_now()
    service.store.save_state(state)
    refreshed = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()["state"]
    assert refreshed["stages"]["ideas"]["status"] == "failed"
    assert "中断" in refreshed["stages"]["ideas"]["error"]


def test_rewriting_an_earlier_chapter_invalidates_downstream_chapters(
    client: TestClient,
):
    sid = create_project(client)
    run_job(
        client,
        sid,
        "POST",
        f"/api/sessions/{sid}/intake",
        json={"message": "六章悬疑故事，成年读者。"},
    )
    assert (
        client.post(
            f"/api/sessions/{sid}/stages/ideas/approve", headers=HEADERS
        ).status_code
        == 200
    )
    for stage in ["overview", "characters", "outline"]:
        run_job(
            client,
            sid,
            "POST",
            f"/api/sessions/{sid}/stages/{stage}/generate",
            json={"feedback": ""},
        )
        assert (
            client.post(
                f"/api/sessions/{sid}/stages/{stage}/approve", headers=HEADERS
            ).status_code
            == 200
        )
    for number in range(1, 7):
        run_job(
            client,
            sid,
            "POST",
            f"/api/sessions/{sid}/chapters/{number}/generate",
            json={"feedback": ""},
        )
    assert (
        client.post(
            f"/api/sessions/{sid}/stages/chapters/approve", headers=HEADERS
        ).status_code
        == 200
    )

    assert (
        client.post(
            f"/api/sessions/{sid}/stages/chapters/reopen", headers=HEADERS
        ).status_code
        == 200
    )
    run_job(
        client,
        sid,
        "POST",
        f"/api/sessions/{sid}/chapters/2/generate",
        json={"feedback": "重写第二章"},
    )
    stale = client.post(f"/api/sessions/{sid}/stages/chapters/approve", headers=HEADERS)
    assert stale.status_code == 409
    assert stale.json()["code"] == "INPUTS_CHANGED"
    assert "3" in stale.json()["detail"]
