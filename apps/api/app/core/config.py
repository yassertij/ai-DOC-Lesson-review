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

    @property
    def is_dev(self) -> bool:
        return self.env in ("development", "test")


settings = Settings()
