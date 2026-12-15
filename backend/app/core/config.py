from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator

class Settings(BaseSettings):
    PROJECT_NAME: str = "MedAssist AI"
    VERSION: str = "1.0.0"
    API_V1_PREFIX: str = "/api/v1"

    APP_NAME: str = "Medication Assistant API"
    ENVIRONMENT: str = "development"
    # Fail-safe default: debug must be opted into explicitly in development.
    DEBUG: bool = False

    DATABASE_URL: str
    # Explicit origins only. Wildcard origins are never combined with
    # credentialed CORS (see app.main); production must set real origins.
    ALLOWED_ORIGINS: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:8080,http://127.0.0.1:8080"
    )

    # In-process rate limits (requests per minute). See app.core.rate_limit;
    # these are abuse brakes, not a substitute for gateway rate limiting.
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MINUTE: int = 60
    RATE_LIMIT_CHAT_PER_MINUTE: int = 30
    RATE_LIMIT_UPLOAD_PER_MINUTE: int = 20
    # Only enable when the app sits behind a proxy you control that strips/
    # overwrites X-Forwarded-For from clients. When False (default), the
    # rate limiter keys on the direct peer address and forwarding headers
    # are ignored, so clients cannot spoof their IP to evade limits.
    TRUST_PROXY_HEADERS: bool = False

    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Gemini API configuration for cloud inference
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-flash-latest"
    GEMINI_ENABLED: bool = True
    GEMINI_TIMEOUT: float = 30.0

    # Legacy Ollama fields (retained for backward compatibility or switching back)
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3:8b"
    EMBEDDING_MODEL: str = "nomic-embed-text"

    # SQL statement logging. Gated on its own flag so DEBUG can stay True without
    # flooding the log with every query — a plausible route to logging patient data
    # in any shared environment. Keep False outside local debugging.
    SQL_ECHO: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_gemini(self) -> "Settings":
        if self.GEMINI_ENABLED and not self.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY must be set if GEMINI_ENABLED is True")
        return self

    @model_validator(mode="after")
    def validate_production(self) -> "Settings":
        """Fail closed on unsafe production configuration.

        Copying an example env file must never silently run production with
        a placeholder secret, debug on, or wildcard CORS origins.
        """
        if self.ENVIRONMENT.strip().lower() != "production":
            return self
        if self.DEBUG:
            raise ValueError("DEBUG must be False when ENVIRONMENT=production")
        secret = (self.SECRET_KEY or "").strip()
        placeholder_markers = (
            "change-me", "changeme", "placeholder", "example",
            "your-", "do-not-use", "ci-testing", "dev-secret", "test-secret",
        )
        if len(secret) < 32 or any(m in secret.lower() for m in placeholder_markers):
            raise ValueError(
                "SECRET_KEY must be a long random value (32+ characters) in "
                "production; placeholder/example secrets are rejected. "
                "Generate one with: openssl rand -hex 32"
            )
        origins = [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]
        if not origins or "*" in origins:
            raise ValueError(
                "ALLOWED_ORIGINS must list explicit origins in production; "
                "wildcard origins are not allowed with credentialed CORS"
            )
        if self.GEMINI_ENABLED and self.GEMINI_API_KEY:
            key = self.GEMINI_API_KEY.strip().lower()
            if any(m in key for m in placeholder_markers):
                raise ValueError(
                    "GEMINI_API_KEY looks like a placeholder in production; "
                    "set a real key or GEMINI_ENABLED=false"
                )
        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        """Parsed CORS origins with any wildcard removed."""
        return [
            o.strip()
            for o in self.ALLOWED_ORIGINS.split(",")
            if o.strip() and o.strip() != "*"
        ]

settings = Settings()
