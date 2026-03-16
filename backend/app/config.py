from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    database_url: str = "postgresql+asyncpg://agentsops:agentsops@postgres:5432/agentsops"

    # App
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:5173"]

    # Sandbox
    sandbox_image: str = "agentsops-sandbox:latest"
    sandbox_timeout_seconds: int = 300
    sandbox_memory_limit: str = "256m"
    sandbox_cpu_quota: int = 50000
    sandbox_pids_limit: int = 64

    # Reaper
    heartbeat_interval_seconds: int = 15
    stale_threshold_seconds: int = 45
    reaper_interval_seconds: int = 15

    # Observer
    observer_rebuild_enabled: bool = False

    # Context
    context_assembly_timeout_seconds: float = 2.0
    context_rebuild_enabled: bool = False

    # OpenTelemetry
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "agentsops-coordinator"


settings = Settings()
