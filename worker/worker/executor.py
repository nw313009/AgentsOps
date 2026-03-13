"""
Execution loop — the core worker logic.

1. Extract trace context from the claimed attempt (coordinator set it).
2. Open a child span so all worker telemetry is linked to the coordinator trace.
3. Emit sandbox_launch_started event.
4. Start the sandbox container (non-blocking after container.start()).
5. Report sandbox-started to coordinator → attempt moves STARTING → RUNNING.
6. Start heartbeat loop BEFORE waiting — long-running sandboxes get multiple beats.
7. Wait for sandbox result concurrently with heartbeat.
8. Stop heartbeat.
9. Submit result to coordinator.
"""

import asyncio

import structlog

from worker.config import worker_settings
from worker.coordinator_client import CoordinatorClient
from worker.heartbeat import heartbeat_loop
from worker.sandbox import start_sandbox, wait_for_sandbox
from worker.telemetry import (
    current_span_id,
    current_trace_id,
    extract_context_from_traceparent,
    get_tracer,
)

log = structlog.get_logger()
tracer = get_tracer()


async def execute_attempt(client: CoordinatorClient, attempt: dict) -> None:
    attempt_id = attempt["id"]
    run_id = attempt["run_id"]

    # Restore coordinator trace context so this worker span is a child of the
    # coordinator's create_run span.
    parent_ctx = extract_context_from_traceparent(attempt.get("trace_id"))

    with tracer.start_as_current_span("worker.execute_attempt", context=parent_ctx) as span:
        trace_id = current_trace_id()
        span_id = current_span_id()

        structlog.contextvars.bind_contextvars(
            attempt_id=attempt_id,
            run_id=run_id,
            trace_id=trace_id,
            worker_id=worker_settings.worker_id,
        )
        log.info("executor.start", attempt_id=attempt_id, run_id=run_id)

        # Fetch the run to retrieve user_input.code
        import httpx

        async with httpx.AsyncClient(timeout=10.0) as http:
            resp = await http.get(
                f"{worker_settings.coordinator_url}/v1/runs/{run_id}",
                headers=client._trace_headers(),
            )
            resp.raise_for_status()
            run_data = resp.json()

        user_input = run_data.get("user_input") or {}
        code: str = user_input.get("code", "")

        # Emit sandbox_launch_started
        await client.emit_event({
            "run_id": run_id,
            "attempt_id": attempt_id,
            "event_type": "sandbox_launch_started",
            "event_source": "worker",
            "severity": "info",
            "payload_json": {"image": worker_settings.sandbox_image},
            "trace_id": trace_id,
            "span_id": span_id,
        })

        # --- Step 1: start the container (non-blocking once container.start() returns) ---
        container, container_id = await asyncio.to_thread(start_sandbox, code)

        # --- Step 2: report sandbox started → coordinator transitions attempt to RUNNING ---
        await client.report_sandbox_started(attempt_id, container_id)

        # --- Step 3: start heartbeat NOW — before we wait for the sandbox to finish ---
        # This ensures long-running sandboxes produce multiple heartbeats and the
        # reaper correctly considers them alive.
        stop_event = asyncio.Event()
        hb_task = asyncio.create_task(
            heartbeat_loop(client, attempt_id, container_id, stop_event)
        )

        # --- Step 4: wait for sandbox result (heartbeat runs concurrently) ---
        sandbox_result = await asyncio.to_thread(
            wait_for_sandbox, container, worker_settings.sandbox_timeout_seconds
        )

        # --- Step 5: stop heartbeat ---
        stop_event.set()
        await hb_task

        # --- Step 6: submit result ---
        if sandbox_result.timed_out:
            result_status = "timed_out"
        elif sandbox_result.exit_code == 0:
            result_status = "succeeded"
        else:
            result_status = "failed"

        result_payload: dict = {
            "status": result_status,
            "exit_code": sandbox_result.exit_code,
            "stdout": sandbox_result.stdout,
            "stderr": sandbox_result.stderr,
        }

        if result_status == "failed":
            result_payload["failure_reason_code"] = "nonzero_exit"
            result_payload["failure_summary"] = f"Exit code {sandbox_result.exit_code}"
        elif result_status == "timed_out":
            result_payload["failure_reason_code"] = "timeout"
            result_payload["failure_summary"] = "Sandbox execution timed out"

        await client.submit_result(attempt_id, result_payload)

        log.info(
            "executor.done",
            attempt_id=attempt_id,
            result_status=result_status,
            exit_code=sandbox_result.exit_code,
        )
        structlog.contextvars.unbind_contextvars(
            "attempt_id", "run_id", "trace_id", "worker_id"
        )
