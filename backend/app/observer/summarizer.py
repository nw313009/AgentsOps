"""
Observer summarizer — Phase 1 placeholder pipeline.

Receives the full event list for a completed run and returns a
human-readable summary string.

PHASE2: replace the stub body with a streaming Bedrock / OpenAI call:
  - Format events as a structured prompt
  - Stream the LLM response back via SSE to the frontend ObserverPanel
  - Persist the final summary as an observer_summary event in the DB
"""

import structlog

log = structlog.get_logger()


async def summarize_run(run_id: str, events: list[dict]) -> str:
    log.info(
        "observer.summarize.placeholder",
        run_id=run_id,
        event_count=len(events),
        note="PHASE2: replace with LLM call",
    )

    type_counts: dict[str, int] = {}
    for event in events:
        t = event.get("event_type", "unknown")
        type_counts[t] = type_counts.get(t, 0) + 1

    final_status = "unknown"
    for event in reversed(events):
        if event.get("event_type") in ("run_succeeded", "run_failed", "run_timed_out", "run_cancelled"):
            final_status = event["event_type"].replace("run_", "")
            break

    lines = [
        f"Run {run_id} completed with status: {final_status}.",
        f"Total events recorded: {len(events)}.",
    ]
    if type_counts:
        breakdown = ", ".join(f"{k}={v}" for k, v in sorted(type_counts.items()))
        lines.append(f"Event breakdown: {breakdown}.")
    lines.append("(Observer LLM analysis not yet implemented — coming in Phase 2.)")

    return " ".join(lines)
