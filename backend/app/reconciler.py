"""
Startup reconciler.

Runs once at coordinator startup. Reconstructs state from Postgres and
detects/kills orphan Docker containers tied to non-terminal attempts.
"""

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.coordinator.service import CoordinatorService
from app.coordinator.state import ATTEMPT_TERMINAL
from app.db.models import Attempt
from app.db.session import _async_session_factory

log = structlog.get_logger()


async def reconcile_on_startup() -> None:
    """
    1. Query Postgres for non-terminal attempts with a sandbox_container_id.
    2. Ask Docker which containers from that set are still alive.
    3. For stale attempts → kill the container and emit events.
    4. For running containers whose attempt is already terminal → kill orphan.
    """
    if _async_session_factory is None:
        log.error("reconciler.db_not_ready")
        return

    log.info("reconciler.start")

    async with _async_session_factory() as session:
        await _reconcile(session)

    log.info("reconciler.done")


async def _reconcile(session: AsyncSession) -> None:
    # All non-terminal attempts that have a container reference
    result = await session.execute(
        select(Attempt).where(
            Attempt.status.notin_([s.value for s in ATTEMPT_TERMINAL]),
            Attempt.sandbox_container_id.isnot(None),
        )
    )
    in_flight = result.scalars().all()
    if not in_flight:
        log.info("reconciler.no_inflight_attempts")
        return

    log.info("reconciler.inflight_attempts", count=len(in_flight))

    live_containers = _get_live_sandbox_containers()
    coordinator = CoordinatorService(session)

    for attempt in in_flight:
        cid = attempt.sandbox_container_id
        if cid in live_containers:
            # Container is alive but coordinator just restarted —
            # this is an orphan. Kill it.
            await coordinator.emit_orphan_detected(attempt.id, cid)
            _force_kill(cid)
            await coordinator.emit_orphan_killed(attempt.id, cid)
            log.warning("reconciler.orphan_killed", attempt_id=str(attempt.id), container_id=cid)
        else:
            # Container is gone, attempt stuck in non-terminal state → reap it
            await coordinator.reap_stale_attempt(attempt)
            log.warning("reconciler.reaped_orphan_attempt", attempt_id=str(attempt.id))

    await session.commit()


def _get_live_sandbox_containers() -> set[str]:
    """Return set of running container IDs labelled as agentsops sandboxes."""
    try:
        import docker

        client = docker.from_env()
        containers = client.containers.list(
            filters={"label": "agentsops.role=sandbox"}
        )
        return {c.id for c in containers}
    except Exception as exc:
        log.warning("reconciler.docker_list_error", error=str(exc))
        return set()


def _force_kill(container_id: str) -> None:
    try:
        import docker

        client = docker.from_env()
        container = client.containers.get(container_id)
        container.stop(timeout=5)
    except Exception:
        try:
            import docker

            client = docker.from_env()
            container = client.containers.get(container_id)
            container.kill()
        except Exception as exc:
            log.warning("reconciler.kill_failed", container_id=container_id, error=str(exc))
