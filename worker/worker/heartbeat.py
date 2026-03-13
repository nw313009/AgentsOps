"""
Heartbeat loop — runs concurrently with sandbox execution.

Sends periodic heartbeats to the coordinator so the reaper knows
this attempt is still alive.
"""

import asyncio

import structlog

from worker.config import worker_settings
from worker.coordinator_client import CoordinatorClient

log = structlog.get_logger()


async def heartbeat_loop(
    client: CoordinatorClient,
    attempt_id: str,
    container_id: str | None,
    stop_event: asyncio.Event,
) -> None:
    interval = worker_settings.heartbeat_interval_seconds
    log.info("heartbeat.started", attempt_id=attempt_id, interval=interval)

    while not stop_event.is_set():
        ok = await client.heartbeat(attempt_id, container_id)
        if not ok:
            log.warning("heartbeat.rejected", attempt_id=attempt_id)
            break
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass

    log.info("heartbeat.stopped", attempt_id=attempt_id)
