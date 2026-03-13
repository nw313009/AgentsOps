"""
Worker-side OpenTelemetry helpers.

Mirrors backend/app/telemetry.py but for the worker process.
The worker extracts trace context from the traceparent stored on the
attempt by the coordinator, then continues the same trace chain.
"""

import structlog
from opentelemetry import context as otel_context
from opentelemetry import propagate as otel_propagate
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

log = structlog.get_logger()


def setup_worker_telemetry(service_name: str, otlp_endpoint: str) -> None:
    """Bootstrap OTel tracing for the worker process."""
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)

    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
            log.info("worker_telemetry.otlp_enabled", endpoint=otlp_endpoint)
        except Exception as exc:
            log.warning("worker_telemetry.otlp_setup_failed", error=str(exc))
    else:
        log.info("worker_telemetry.no_op", reason="OTEL_EXPORTER_OTLP_ENDPOINT not set")

    trace.set_tracer_provider(provider)


def get_tracer(name: str = "agentsops-worker") -> trace.Tracer:
    return trace.get_tracer(name)


def extract_context_from_traceparent(traceparent: str | None) -> otel_context.Context:
    """
    Re-hydrate a W3C traceparent string into an OTel context.

    The coordinator stores the full traceparent on attempts.trace_id so the
    worker can attach its spans as children of the coordinator's span.

    Returns the current (empty) context if traceparent is absent or invalid.
    """
    if not traceparent:
        return otel_context.get_current()
    try:
        return otel_propagate.extract({"traceparent": traceparent})
    except Exception as exc:
        log.warning("worker_telemetry.bad_traceparent", traceparent=traceparent, error=str(exc))
        return otel_context.get_current()


def current_trace_id() -> str | None:
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx and ctx.trace_id:
        return format(ctx.trace_id, "032x")
    return None


def current_span_id() -> str | None:
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx and ctx.span_id:
        return format(ctx.span_id, "016x")
    return None
