from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Clearly fake development-only fallback. Non-development environments must
# provide a real secret through JWT_SECRET_KEY or startup fails.
DEV_JWT_SECRET_KEY = "dev-only-insecure-jwt-secret-change-me"
_INSECURE_JWT_SECRET_KEYS = {
    DEV_JWT_SECRET_KEY,
    "replace-with-a-strong-random-secret-key",
    "dev-only-insecure-change-me-generate-a-real-secret",
}
_DEVELOPMENT_ENVIRONMENTS = {"development", "dev", "test", "testing"}


class Settings(BaseSettings):
    app_name: str = "Bharat Terminal"
    environment: str = "development"
    allowed_origins: str = "http://localhost:5173"
    database_url: str = "sqlite:///./bharat_terminal.db"
    sql_echo: bool = False

    # Authentication / JWT (Phase 3)
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, gt=0)

    # Authentication rate limiting (Phase 3)
    auth_rate_limit_max_requests: int = Field(default=5, gt=0)
    auth_rate_limit_window_seconds: int = Field(default=60, gt=0)

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _validate_security_settings(self) -> "Settings":
        if self.jwt_algorithm != "HS256":
            raise ValueError("JWT_ALGORITHM must be HS256")

        environment = (self.environment or "").strip().lower()
        secret = (self.jwt_secret_key or "").strip()
        uses_insecure_default = not secret or secret in _INSECURE_JWT_SECRET_KEYS

        if uses_insecure_default:
            if environment not in _DEVELOPMENT_ENVIRONMENTS:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong non-placeholder secret "
                    f"when ENVIRONMENT={self.environment!r}"
                )
            self.jwt_secret_key = DEV_JWT_SECRET_KEY
        else:
            self.jwt_secret_key = secret

        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


settings = Settings()
