import uuid

from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    coordinator_url: str = "http://coordinator:8000"
    worker_id: str = f"worker-{uuid.uuid4().hex[:8]}"
    poll_interval_seconds: int = 3
    heartbeat_interval_seconds: int = 15

    sandbox_image: str = "agentsops-sandbox:latest"
    sandbox_timeout_seconds: int = 300
    sandbox_memory_limit: str = "256m"
    sandbox_cpu_quota: int = 50000
    sandbox_pids_limit: int = 64

    log_level: str = "INFO"
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "agentsops-worker"


worker_settings = WorkerSettings()
