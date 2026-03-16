import asyncio
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from app.config import settings
from app.db.session import dispose_db, init_db
from app.logging_config import configure_logging
from app.telemetry import setup_telemetry

configure_logging(settings.log_level)
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("startup.begin", service="agentsops-coordinator")
    setup_telemetry(settings.otel_service_name, settings.otel_exporter_otlp_endpoint)
    init_db(settings.database_url)
    log.info("startup.db_ready")

    # Run startup reconciliation (detect orphan containers from previous crash)
    from app.reconciler import reconcile_on_startup

    try:
        await reconcile_on_startup()
        log.info("startup.reconciliation_complete")
    except Exception as exc:
        log.warning("startup.reconciliation_failed", error=str(exc))

    # Start reaper background loop
    from app.reaper import reaper_loop

    reaper_task = asyncio.create_task(reaper_loop())
    log.info("startup.reaper_started")

    yield

    log.info("shutdown.begin")
    reaper_task.cancel()
    try:
        await reaper_task
    except asyncio.CancelledError:
        pass
    await dispose_db()
    log.info("shutdown.complete")


app = FastAPI(
    title="AgentOps Lab — Coordinator",
    version="0.1.0",
    description="Phase 1 — Foundational Loop",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FastAPIInstrumentor.instrument_app(app)

# ── Routers ───────────────────────────────────────────────────────────────
from app.api import artifacts, attempts, context, events, health, observer, runs, worker_api  # noqa: E402

app.include_router(health.router)
app.include_router(runs.router, prefix="/v1")
app.include_router(attempts.router, prefix="/v1")
app.include_router(events.router, prefix="/v1")
app.include_router(artifacts.router, prefix="/v1")
app.include_router(worker_api.router, prefix="/v1")
app.include_router(observer.router, prefix="/v1")
app.include_router(context.router, prefix="/v1")