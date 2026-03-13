# Phase 1 — Proof Paths

Three concrete scenarios that verify the stale-attempt reaper and orphan
reconciliation work end-to-end.  All commands assume you are in the repo root
and the stack is running (`docker compose up -d`).

---

## Prerequisites

```powershell
# Confirm all services are healthy
docker compose ps

# Confirm the sandbox image exists (needed for scenario 1 & 2)
docker images agentsops-sandbox
```

If the sandbox image is missing, build it first:

```powershell
docker build -f sandbox/Dockerfile.sandbox -t agentsops-sandbox:latest ./sandbox
```

---

## Scenario 1 — Long-running sandbox with live heartbeats

This shows that heartbeats begin **before** the sandbox finishes, producing
multiple beats for a task that runs longer than one heartbeat interval (15 s).

### 1a. Submit a 60-second run

```powershell
$body = @{
    task_type = "demo_sleep"
    user_input = @{ code = "import time; print('sleeping...'); time.sleep(60); print('done')" }
    timeout_seconds = 120
} | ConvertTo-Json -Depth 3

$response = Invoke-RestMethod `
    -Uri "http://localhost:8000/v1/runs" `
    -Method POST `
    -ContentType "application/json" `
    -Body $body

$runId = $response.id
Write-Host "Run ID: $runId"
```

Or with curl:

```bash
RUN_ID=$(curl -s -X POST http://localhost:8000/v1/runs \
  -H "Content-Type: application/json" \
  -d '{"task_type":"demo_sleep","user_input":{"code":"import time; print(\"sleeping...\"); time.sleep(60); print(\"done\")"},"timeout_seconds":120}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
echo "Run ID: $RUN_ID"
```

### 1b. Watch heartbeats arrive while the sandbox is running

```powershell
# Poll attempt status — you should see last_heartbeat_at increment every ~15 s
# while status is still "running"
while ($true) {
    $attempt = Invoke-RestMethod "http://localhost:8000/v1/runs/$runId/attempts"
    $attempt.items[0] | Select-Object status, last_heartbeat_at
    Start-Sleep 10
}
```

**Expected**: `status = running`, `last_heartbeat_at` advances every ~15 s
(the heartbeat interval).  After ~60 s the sandbox exits, status becomes
`succeeded`.

### 1c. Verify trace chain

```powershell
$events = Invoke-RestMethod "http://localhost:8000/v1/runs/$runId/events"
$events.items | Select-Object event_type, event_source, trace_id, span_id
```

**Expected**: all events share the same `trace_id`.  Worker-emitted events
(`event_source = worker`) will have a non-null `trace_id` matching the
coordinator-side `trace_id` stored on the attempt — confirming end-to-end
trace propagation.

---

## Scenario 2 — Kill worker mid-run → observe stale reaper

This verifies that when the worker dies the reaper marks the attempt as
`failed` after the stale window (45 s from last heartbeat).

### 2a. Start a new 120-second run

```powershell
$body = @{
    task_type = "demo_sleep_long"
    user_input = @{ code = "import time; time.sleep(120)" }
    timeout_seconds = 180
} | ConvertTo-Json -Depth 3

$r = Invoke-RestMethod `
    -Uri "http://localhost:8000/v1/runs" `
    -Method POST `
    -ContentType "application/json" `
    -Body $body

$runId = $r.id
Write-Host "Run ID: $runId"
```

### 2b. Wait until the attempt reaches `running` status

```powershell
do {
    Start-Sleep 3
    $status = (Invoke-RestMethod "http://localhost:8000/v1/runs/$runId/attempts").items[0].status
    Write-Host "Attempt status: $status"
} while ($status -ne "running")
```

### 2c. Kill the worker

```powershell
docker compose stop worker
```

The sandbox container is still alive inside Docker at this point, but the
worker is gone and will send no more heartbeats.

### 2d. Wait for the reaper

The coordinator reaper runs every **30 s** and marks attempts stale if
`last_heartbeat_at` is older than **45 s**.  Wait ~60–75 s:

```powershell
Start-Sleep 75

$attempt = (Invoke-RestMethod "http://localhost:8000/v1/runs/$runId/attempts").items[0]
$attempt | Select-Object status, failure_reason_code, failure_summary
```

**Expected**:
```
status               : failed
failure_reason_code  : stale_heartbeat
failure_summary      : Attempt marked stale by reaper ...
```

Check coordinator logs to confirm the reaper fired:

```powershell
docker compose logs coordinator | Select-String "reaper"
```

Look for lines like:
```
reaper.stale_attempt_detected   attempt_id=... last_heartbeat_at=...
reaper.attempt_reaped            attempt_id=...
```

### 2e. Clean up orphan container

The sandbox container from the killed worker is now an orphan.  You can
verify it's still running:

```powershell
docker ps --filter "label=agentsops.role=sandbox"
```

Restart the worker — it will **not** clean up the orphan (that's the
coordinator's job on restart).  Instead, proceed to Scenario 3.

---

## Scenario 3 — Orphan reconciliation on coordinator restart

This verifies `reconciler.py` kills containers whose attempts are no longer
`running` or `starting` in the database.

> **Tip**: run Scenario 2 first so you have a real orphan container.
> Alternatively, manually start a container with the sandbox label:
>
> ```powershell
> docker run -d --label agentsops.role=sandbox --name fake-orphan alpine sleep 600
> ```

### 3a. Confirm orphan exists

```powershell
docker ps --filter "label=agentsops.role=sandbox" --format "table {{.ID}}\t{{.Names}}\t{{.Status}}"
```

**Expected**: one or more containers with `agentsops.role=sandbox` label that
are `Up` but whose attempt ID is either absent from the DB or in a terminal
state.

### 3b. Restart the coordinator

```powershell
docker compose restart coordinator
```

### 3c. Check reconciler output in coordinator logs

```powershell
docker compose logs coordinator | Select-String "reconcil"
```

Look for lines like:

```
reconciler.startup_begin
reconciler.orphan_detected  container_id=abc123  attempt_id=<none or stale>
reconciler.orphan_killed    container_id=abc123
reconciler.startup_complete  orphans_killed=1
```

### 3d. Confirm the container is gone

```powershell
docker ps --filter "label=agentsops.role=sandbox"
```

**Expected**: no containers listed — the reconciler stopped and removed them.

---

## Quick reference: relevant timeouts & intervals

| Parameter                     | Value  | Location                            |
|-------------------------------|--------|-------------------------------------|
| Heartbeat interval            | 15 s   | `worker/worker/config.py`           |
| Stale attempt threshold       | 45 s   | `backend/app/reaper.py`             |
| Reaper check interval         | 30 s   | `backend/app/reaper.py`             |
| Default sandbox timeout       | 300 s  | `worker/worker/config.py`           |

Adjust `SANDBOX_TIMEOUT_SECONDS` in `.env` if you want a faster timeout
test — e.g. set it to `30` and submit a `sleep 60` task to trigger a
`timed_out` result without waiting 5 minutes.
