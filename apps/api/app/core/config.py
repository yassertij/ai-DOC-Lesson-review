from pathlib import Path

from pydantic_settings import BaseSettings

API_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    env: str = "development"
    deploy_profile: str = "A"
    database_url: str = f"sqlite:///{(API_DIR / 'dev.db').as_posix()}"  # profile A without Docker
    frontend_origin: str = "http://localhost:3000"
    # Spec §4.1
    session_idle_days: int = 14
    session_absolute_days: int = 30
    session_rotate_hours: int = 24
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    verify_token_hours: int = 24
    reset_token_minutes: int = 30
    # Spec §11.4: stricter limit on auth routes, per IP per minute.
    auth_rate_per_minute: int = 20

    # Spec §4.2 / §11.3 / §11.2
    master_key: str = ""  # base64, 32 bytes
    master_key_version: int = 1
    storage_dir: str = (API_DIR / "storage").as_posix()
    max_file_mb: int = 25
    max_pdf_pages: int = 500
    max_in_flight_per_user: int = 20
    zip_max_entries: int = 1000
    zip_max_uncompressed_mb: int = 100
    zip_max_ratio: int = 100
    download_url_seconds: int = 300
    # "inline": API runs processing in a background task; "external": a worker process does.
    worker_mode: str = "inline"
    # Spec §4.10: Ollama is reachable only at this server-set URL; empty disables it.
    ollama_url: str = ""
    ai_timeout_seconds: float = 60
    # Spec §4.4 RAG. A chunk is relevant if it holds this share of the question's terms, or if its
    # cosine similarity reaches rag_min_similarity (model-dependent: tune on docs/evaluation.md).
    rag_top_k: int = 8
    rag_min_coverage: float = 0.5
    rag_min_similarity: float = 0.45
    rag_history_messages: int = 6
    summary_group_words: int = 3000

    @property
    def is_dev(self) -> bool:
        return self.env in ("development", "test")


settings = Settings()
