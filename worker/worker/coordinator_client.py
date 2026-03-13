"""
HTTP client for Coordinator API.

The worker NEVER writes to Postgres directly.
All state mutations go through these Coordinator endpoints.

Trace context is injected into every outgoing request via W3C traceparent
headers so the coordinator can link incoming events/heartbeats/results back
to the worker's span.
"""

from typing import Any

import httpx
import structlog
from opentelemetry import propagate as otel_propagate

from worker.config import worker_settings

log = structlog.get_logger()

BASE = worker_settings.coordinator_url.rstrip("/")
TIMEOUT = httpx.Timeout(30.0, connect=10.0)


class CoordinatorClient:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(base_url=f"{BASE}/v1", timeout=TIMEOUT)

    def _trace_headers(self) -> dict[str, str]:
        """Return W3C traceparent (and tracestate if present) for the active span."""
        headers: dict[str, str] = {}
        otel_propagate.inject(headers)
        return headers

    async def claim_attempt(self) -> dict | None:
        """Poll for a queued attempt. Returns attempt dict or None."""
        try:
            resp = await self._client.post(
                "/attempts/claim",
                params={"worker_id": worker_settings.worker_id},
                headers=self._trace_headers(),
            )
            if resp.status_code == 204:
                return None
            if resp.status_code == 409:
                return None
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as exc:
            log.warning("client.claim_error", status=exc.response.status_code)
            return None
        except httpx.RequestError as exc:
            log.error("client.claim_request_error", error=str(exc))
            return None

    async def report_sandbox_started(
        self, attempt_id: str, container_id: str
    ) -> dict | None:
        resp = await self._client.post(
            f"/attempts/{attempt_id}/sandbox-started",
            params={"sandbox_container_id": container_id},
            headers=self._trace_headers(),
        )
        resp.raise_for_status()
        return resp.json()

    async def heartbeat(
        self, attempt_id: str, container_id: str | None = None
    ) -> bool:
        try:
            resp = await self._client.post(
                f"/attempts/{attempt_id}/heartbeat",
                json={
                    "worker_id": worker_settings.worker_id,
                    "sandbox_container_id": container_id,
                },
                headers=self._trace_headers(),
            )
            return resp.status_code == 200
        except Exception as exc:
            log.warning("client.heartbeat_error", error=str(exc))
            return False

    async def submit_result(self, attempt_id: str, payload: dict) -> dict | None:
        resp = await self._client.post(
            f"/attempts/{attempt_id}/result",
            json=payload,
            headers=self._trace_headers(),
        )
        resp.raise_for_status()
        return resp.json()

    async def emit_event(self, event: dict) -> None:
        try:
            await self._client.post(
                "/events",
                json=event,
                headers=self._trace_headers(),
            )
        except Exception as exc:
            log.warning("client.emit_event_error", error=str(exc))

    async def close(self) -> None:
        await self._client.aclose()
