from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient


def wait_job(
    client: TestClient, sid: str, job_id: str, timeout: float = 60.0
) -> dict[str, Any]:
    deadline = time.time() + timeout
    last: dict[str, Any] = {}
    while time.time() < deadline:
        response = client.get(
            f"/api/sessions/{sid}/jobs", headers={"Authorization": "Bearer test-token"}
        )
        assert response.status_code == 200, response.text
        jobs = response.json()["jobs"]
        last = next((job for job in jobs if job["id"] == job_id), {})
        if last.get("status") in {"succeeded", "failed", "cancelled", "interrupted"}:
            return last
        time.sleep(0.05)
    raise TimeoutError(f"job {job_id} did not finish: {last}")


def run_job(
    client: TestClient, sid: str, method: str, path: str, **kwargs
) -> dict[str, Any]:
    response = client.request(
        method, path, headers={"Authorization": "Bearer test-token"}, **kwargs
    )
    assert response.status_code in {200, 201, 202}, response.text
    payload = response.json()
    if "job" not in payload:
        return payload
    job = wait_job(client, sid, payload["job"]["id"])
    assert job["status"] == "succeeded", job
    return job
