"""
Run and Attempt state machines.

Run flow:   PENDING → QUEUED → CONTEXT_LOADING → RUNNING → terminal
Attempt flow: PENDING → QUEUED → STARTING → RUNNING → terminal

Terminal states for Run:  SUCCEEDED, FAILED, TIMED_OUT, CANCELLED
Terminal states for Attempt: SUCCEEDED, FAILED, TIMED_OUT, CANCELLED
"""

from enum import StrEnum


class RunStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    CONTEXT_LOADING = "context_loading"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    CANCELLATION_REQUESTED = "cancellation_requested"


class AttemptStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    STARTING = "starting"
    RUNNING = "running"
    CANCELLATION_REQUESTED = "cancellation_requested"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


RUN_TERMINAL = frozenset({
    RunStatus.SUCCEEDED,
    RunStatus.FAILED,
    RunStatus.TIMED_OUT,
    RunStatus.CANCELLED,
})

ATTEMPT_TERMINAL = frozenset({
    AttemptStatus.SUCCEEDED,
    AttemptStatus.FAILED,
    AttemptStatus.TIMED_OUT,
    AttemptStatus.CANCELLED,
})

VALID_RUN_TRANSITIONS: dict[RunStatus, set[RunStatus]] = {
    RunStatus.PENDING: {RunStatus.QUEUED, RunStatus.CANCELLED},
    RunStatus.QUEUED: {RunStatus.CONTEXT_LOADING, RunStatus.CANCELLATION_REQUESTED, RunStatus.CANCELLED},
    RunStatus.CONTEXT_LOADING: {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.CANCELLATION_REQUESTED, RunStatus.CANCELLED},
    RunStatus.RUNNING: {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.TIMED_OUT, RunStatus.CANCELLATION_REQUESTED},
    RunStatus.CANCELLATION_REQUESTED: {RunStatus.CANCELLED, RunStatus.FAILED, RunStatus.SUCCEEDED, RunStatus.TIMED_OUT},
    RunStatus.SUCCEEDED: set(),
    RunStatus.FAILED: set(),
    RunStatus.TIMED_OUT: set(),
    RunStatus.CANCELLED: set(),
}

VALID_ATTEMPT_TRANSITIONS: dict[AttemptStatus, set[AttemptStatus]] = {
    AttemptStatus.PENDING: {AttemptStatus.QUEUED, AttemptStatus.CANCELLED},
    AttemptStatus.QUEUED: {AttemptStatus.STARTING, AttemptStatus.CANCELLATION_REQUESTED, AttemptStatus.CANCELLED},
    AttemptStatus.STARTING: {AttemptStatus.RUNNING, AttemptStatus.FAILED, AttemptStatus.CANCELLATION_REQUESTED, AttemptStatus.CANCELLED},
    AttemptStatus.RUNNING: {AttemptStatus.SUCCEEDED, AttemptStatus.FAILED, AttemptStatus.TIMED_OUT, AttemptStatus.CANCELLATION_REQUESTED},
    AttemptStatus.CANCELLATION_REQUESTED: {AttemptStatus.CANCELLED, AttemptStatus.FAILED, AttemptStatus.SUCCEEDED, AttemptStatus.TIMED_OUT},
    AttemptStatus.SUCCEEDED: set(),
    AttemptStatus.FAILED: set(),
    AttemptStatus.TIMED_OUT: set(),
    AttemptStatus.CANCELLED: set(),
}


class InvalidTransitionError(ValueError):
    pass


def assert_run_transition(current: str, target: str) -> None:
    allowed = VALID_RUN_TRANSITIONS.get(RunStatus(current), set())
    if RunStatus(target) not in allowed:
        raise InvalidTransitionError(
            f"Invalid run transition: {current} → {target}"
        )


def assert_attempt_transition(current: str, target: str) -> None:
    allowed = VALID_ATTEMPT_TRANSITIONS.get(AttemptStatus(current), set())
    if AttemptStatus(target) not in allowed:
        raise InvalidTransitionError(
            f"Invalid attempt transition: {current} → {target}"
        )


def is_run_terminal(status: str) -> bool:
    return RunStatus(status) in RUN_TERMINAL


def is_attempt_terminal(status: str) -> bool:
    return AttemptStatus(status) in ATTEMPT_TERMINAL
