"""
Docker sandbox launcher.

Security constraints enforced:
  - non-root user (sandbox uid 1000)
  - --network none (network_disabled)
  - read-only root filesystem
  - tmpfs /tmp for scratch
  - memory limit
  - CPU quota
  - pids-limit
  - --no-new-privileges (security_opt)
  - image pinned (configurable, digest-pin in production)
  - explicit timeout
  - args list only — NO shell strings

API:
  start_sandbox(code)           → (container, container_id)  — returns quickly
  wait_for_sandbox(container)   → SandboxResult              — blocks until done
  launch_sandbox(code)          → SandboxResult              — convenience: start + wait
"""

import docker
import docker.errors
import structlog

from worker.config import worker_settings

log = structlog.get_logger()


class SandboxResult:
    def __init__(
        self,
        container_id: str,
        stdout: str,
        stderr: str,
        exit_code: int,
        timed_out: bool = False,
    ):
        self.container_id = container_id
        self.stdout = stdout
        self.stderr = stderr
        self.exit_code = exit_code
        self.timed_out = timed_out


def start_sandbox(code: str):
    """
    Create and start the sandbox container, then return immediately.

    Returns (container, container_id). The container is running but we do NOT
    wait for it to finish — call wait_for_sandbox() to collect the result.
    This split lets the heartbeat loop run concurrently with sandbox execution.

    Blocking Docker call — run via asyncio.to_thread().
    """
    client = docker.from_env()
    image = worker_settings.sandbox_image

    log.info("sandbox.creating", image=image)

    container = client.containers.create(
        image=image,
        command=["python", "runner.py"],
        environment={"CODE_PAYLOAD": code},
        labels={"agentsops.role": "sandbox"},
        network_disabled=True,
        read_only=True,
        mem_limit=worker_settings.sandbox_memory_limit,
        cpu_period=100000,
        cpu_quota=worker_settings.sandbox_cpu_quota,
        pids_limit=worker_settings.sandbox_pids_limit,
        security_opt=["no-new-privileges"],
        tmpfs={"/tmp": "size=64m,noexec"},
        detach=True,
    )

    container.start()
    log.info("sandbox.started", container_id=container.id)
    return container, container.id


def wait_for_sandbox(container, timeout: int | None = None) -> SandboxResult:
    """
    Block until the sandbox container exits (or times out), then return the result.

    Must be called after start_sandbox(). Cleans up the container on exit.
    Blocking Docker call — run via asyncio.to_thread().
    """
    if timeout is None:
        timeout = worker_settings.sandbox_timeout_seconds

    container_id = container.id

    try:
        result = container.wait(timeout=timeout)
        exit_code = result.get("StatusCode", -1)

        MAX_OUTPUT = 50_000
        stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")[:MAX_OUTPUT]
        stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")[:MAX_OUTPUT]

        log.info("sandbox.exited", container_id=container_id, exit_code=exit_code)

        return SandboxResult(
            container_id=container_id,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
        )

    except Exception as exc:
        log.warning("sandbox.timeout_or_error", container_id=container_id, error=str(exc))
        try:
            container.stop(timeout=5)
        except Exception:
            try:
                container.kill()
            except Exception:
                pass

        MAX_OUTPUT = 50_000
        stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")[:MAX_OUTPUT]
        stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")[:MAX_OUTPUT]

        return SandboxResult(
            container_id=container_id,
            stdout=stdout,
            stderr=stderr,
            exit_code=-1,
            timed_out=True,
        )

    finally:
        try:
            container.remove(force=True)
        except Exception:
            pass


def launch_sandbox(code: str) -> SandboxResult:
    """
    Convenience wrapper: start + wait in one blocking call.

    Use start_sandbox() + wait_for_sandbox() directly when you need the
    heartbeat loop to run concurrently (i.e. always in production).
    """
    container, _ = start_sandbox(code)
    return wait_for_sandbox(container)
