"""
Stale-attempt reaper.

Runs as an asyncio background task inside the coordinator process.
Every `reaper_interval_seconds` it scans for attempts whose
last_heartbeat_at is older than `stale_threshold_seconds` and
marks them timed-out.

Also forcibly stops/kills the sandbox container via Docker API.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.coordinator.service import CoordinatorService
from app.coordinator.state import ATTEMPT_TERMINAL, AttemptStatus
from app.db.models import Attempt
from app.db.session import _async_session_factory

log = structlog.get_logger()


async def reaper_loop() -> None:
    """Long-running loop — call once at startup via asyncio.create_task."""
    interval = settings.reaper_interval_seconds
    log.info("reaper.started", interval_seconds=interval)
    while True:
        try:
            await _reap_once()
        except Exception as exc:
            log.error("reaper.cycle_error", error=str(exc))
        await asyncio.sleep(interval)


async def _reap_once() -> None:
    if _async_session_factory is None:
        return

    threshold = datetime.now(timezone.utc) - timedelta(seconds=settings.stale_threshold_seconds)

    async with _async_session_factory() as session:
        # Find non-terminal attempts with stale heartbeats
        result = await session.execute(
            select(Attempt).where(
                Attempt.status.notin_([s.value for s in ATTEMPT_TERMINAL]),
                Attempt.last_heartbeat_at.isnot(None),
                Attempt.last_heartbeat_at < threshold,
            )
        )
        stale_attempts = result.scalars().all()

        if not stale_attempts:
            return

        log.info("reaper.found_stale", count=len(stale_attempts))
        coordinator = CoordinatorService(session)

        for attempt in stale_attempts:
            await coordinator.reap_stale_attempt(attempt)
            _force_stop_container(attempt.sandbox_container_id)


def _force_stop_container(container_id: str | None) -> None:
    """Best-effort docker stop → docker kill for a sandbox container."""
    if not container_id:
        return
    try:
        import docker

        client = docker.from_env()
        container = client.containers.get(container_id)
        log.info("reaper.stopping_container", container_id=container_id)
        container.stop(timeout=5)
    except Exception:
        try:
            import docker

            client = docker.from_env()
            container = client.containers.get(container_id)
            container.kill()
            log.info("reaper.killed_container", container_id=container_id)
        except Exception as exc:
            log.warning("reaper.container_cleanup_failed", container_id=container_id, error=str(exc))
