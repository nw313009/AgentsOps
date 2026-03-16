"""Lifecycle / state machine tests — pure logic, no DB required."""

import pytest

from app.coordinator.state import (
    ATTEMPT_TERMINAL,
    AttemptStatus,
    InvalidTransitionError,
    RUN_TERMINAL,
    RunStatus,
    VALID_ATTEMPT_TRANSITIONS,
    VALID_RUN_TRANSITIONS,
    assert_attempt_transition,
    assert_run_transition,
    is_attempt_terminal,
    is_run_terminal,
)


class TestRunTransitions:
    @pytest.mark.parametrize(
        "src, dst",
        [
            (pair[0], t)
            for pair in VALID_RUN_TRANSITIONS.items()
            for t in pair[1]
        ],
    )
    def test_allowed_transitions(self, src, dst):
        assert_run_transition(src, dst)

    def test_pending_to_queued(self):
        assert_run_transition("pending", "queued")

    def test_queued_to_context_loading(self):
        assert_run_transition("queued", "context_loading")

    def test_context_loading_to_running(self):
        assert_run_transition("context_loading", "running")

    def test_running_to_succeeded(self):
        assert_run_transition("running", "succeeded")

    def test_running_to_failed(self):
        assert_run_transition("running", "failed")

    def test_running_to_timed_out(self):
        assert_run_transition("running", "timed_out")

    def test_invalid_succeeded_to_running(self):
        with pytest.raises(InvalidTransitionError):
            assert_run_transition("succeeded", "running")

    def test_invalid_failed_to_succeeded(self):
        with pytest.raises(InvalidTransitionError):
            assert_run_transition("failed", "succeeded")

    def test_invalid_pending_to_running(self):
        with pytest.raises(InvalidTransitionError):
            assert_run_transition("pending", "running")

    def test_terminal_states_have_no_transitions(self):
        for status in RUN_TERMINAL:
            assert VALID_RUN_TRANSITIONS[status] == set()


class TestAttemptTransitions:
    @pytest.mark.parametrize(
        "src, dst",
        [
            (pair[0], t)
            for pair in VALID_ATTEMPT_TRANSITIONS.items()
            for t in pair[1]
        ],
    )
    def test_allowed_transitions(self, src, dst):
        assert_attempt_transition(src, dst)

    def test_queued_to_starting(self):
        assert_attempt_transition("queued", "starting")

    def test_starting_to_running(self):
        assert_attempt_transition("starting", "running")

    def test_running_to_succeeded(self):
        assert_attempt_transition("running", "succeeded")

    def test_invalid_succeeded_to_running(self):
        with pytest.raises(InvalidTransitionError):
            assert_attempt_transition("succeeded", "running")

    def test_invalid_pending_to_running(self):
        with pytest.raises(InvalidTransitionError):
            assert_attempt_transition("pending", "running")

    def test_terminal_states_have_no_transitions(self):
        for status in ATTEMPT_TERMINAL:
            assert VALID_ATTEMPT_TRANSITIONS[status] == set()


class TestTerminalPredicates:
    @pytest.mark.parametrize("status", list(RunStatus))
    def test_is_run_terminal(self, status):
        expected = status in RUN_TERMINAL
        assert is_run_terminal(status) is expected

    @pytest.mark.parametrize("status", list(AttemptStatus))
    def test_is_attempt_terminal(self, status):
        expected = status in ATTEMPT_TERMINAL
        assert is_attempt_terminal(status) is expected

    def test_run_terminal_set_is_exactly_four(self):
        assert RUN_TERMINAL == frozenset({
            RunStatus.SUCCEEDED, RunStatus.FAILED,
            RunStatus.TIMED_OUT, RunStatus.CANCELLED,
        })

    def test_attempt_terminal_set_is_exactly_four(self):
        assert ATTEMPT_TERMINAL == frozenset({
            AttemptStatus.SUCCEEDED, AttemptStatus.FAILED,
            AttemptStatus.TIMED_OUT, AttemptStatus.CANCELLED,
        })

    def test_every_run_status_has_transition_entry(self):
        for status in RunStatus:
            assert status in VALID_RUN_TRANSITIONS

    def test_every_attempt_status_has_transition_entry(self):
        for status in AttemptStatus:
            assert status in VALID_ATTEMPT_TRANSITIONS
