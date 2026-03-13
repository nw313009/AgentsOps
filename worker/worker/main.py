"""
Worker entry point.

Polls the Coordinator for queued attempts, claims one, executes it,
and loops. Never writes to Postgres directly.
"""

import asyncio
import logging
import sys

import structlog

from worker.config import worker_settings
from worker.coordinator_client import CoordinatorClient
from worker.executor import execute_attempt
from worker.telemetry import setup_worker_telemetry

# ── Logging ───────────────────────────────────────────────────────────────
level = getattr(logging, worker_settings.log_level.upper(), logging.INFO)
is_dev = worker_settings.log_level.upper() == "DEBUG"

shared_processors: list[structlog.types.Processor] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_logger_name,
    structlog.stdlib.add_log_level,
    structlog.processors.TimeStamper(fmt="iso"),
]

renderer: structlog.types.Processor = (
    structlog.dev.ConsoleRenderer() if is_dev else structlog.processors.JSONRenderer()
)

structlog.configure(
    processors=[*shared_processors, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

formatter = structlog.stdlib.ProcessorFormatter(
    processor=renderer, foreign_pre_chain=shared_processors
)
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(formatter)
root = logging.getLogger()
root.handlers.clear()
root.addHandler(handler)
root.setLevel(level)

# ── Telemetry ─────────────────────────────────────────────────────────────
setup_worker_telemetry(
    worker_settings.otel_service_name,
    worker_settings.otel_exporter_otlp_endpoint,
)

log = structlog.get_logger()


async def main() -> None:
    client = CoordinatorClient()
    poll_interval = worker_settings.poll_interval_seconds

    log.info(
        "worker.started",
        worker_id=worker_settings.worker_id,
        coordinator=worker_settings.coordinator_url,
        poll_interval=poll_interval,
    )

    try:
        while True:
            attempt = await client.claim_attempt()
            if attempt is None:
                await asyncio.sleep(poll_interval)
                continue

            try:
                await execute_attempt(client, attempt)
            except Exception as exc:
                log.error(
                    "worker.execution_error",
                    attempt_id=attempt.get("id"),
                    error=str(exc),
                )
                # Try to report failure to coordinator
                try:
                    await client.submit_result(attempt["id"], {
                        "status": "failed",
                        "failure_reason_code": "worker_error",
                        "failure_summary": str(exc)[:2000],
                    })
                except Exception:
                    pass

    except asyncio.CancelledError:
        log.info("worker.shutting_down")
    finally:
        await client.close()
        log.info("worker.stopped")


if __name__ == "__main__":
    asyncio.run(main())
