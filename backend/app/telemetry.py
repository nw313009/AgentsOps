import structlog
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

log = structlog.get_logger()


def setup_telemetry(service_name: str, otlp_endpoint: str) -> None:
    """
    Bootstrap OpenTelemetry tracing.

    Trace begins at run submission and propagates
    coordinator → worker → sandbox wrapper.

    If otlp_endpoint is empty the tracer still works as a no-op
    so all instrumentation code is safe in any environment.
    """
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)

    if otlp_endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
            log.info("telemetry.otlp_enabled", endpoint=otlp_endpoint)
        except Exception as exc:
            log.warning("telemetry.otlp_setup_failed", error=str(exc))
    else:
        log.info("telemetry.no_op", reason="OTEL_EXPORTER_OTLP_ENDPOINT not set")

    trace.set_tracer_provider(provider)


def get_tracer(name: str = "agentsops") -> trace.Tracer:
    return trace.get_tracer(name)


def current_trace_id() -> str | None:
    """Extract the current W3C trace ID as a hex string, or None."""
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx and ctx.trace_id:
        return format(ctx.trace_id, "032x")
    return None


def current_span_id() -> str | None:
    """Extract the current span ID as a hex string, or None."""
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx and ctx.span_id:
        return format(ctx.span_id, "016x")
    return None


def get_traceparent() -> str | None:
    """
    Return the full W3C traceparent string for the current span, or None.

    Format: 00-{32-hex trace_id}-{16-hex span_id}-01

    This is stored in attempts.trace_id (VARCHAR 64) so the worker can
    reconstruct the parent context and continue the same trace chain.

    TODO: Phase 2 — add a dedicated `traceparent` column to the attempts table
    and keep `trace_id` as a plain 32-hex string for direct querying.
    """
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx and ctx.trace_id and ctx.span_id:
        return f"00-{ctx.trace_id:032x}-{ctx.span_id:016x}-01"
    return None
