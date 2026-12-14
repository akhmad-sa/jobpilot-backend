from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_ENV: str = "development"
    APP_NAME: str = "JobPilot"
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = "dev-secret-key"
    ENCRYPTION_KEY: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080  # 7 hari

    FRONTEND_URL: str = "https://jobpilot.nys.localhost"
    API_URL: str = "https://api.jobpilot.nys.localhost"

    POSTGRES_HOST: str = "jobpilot-db"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "jobpilot"
    POSTGRES_USER: str = "jobpilot_user"
    POSTGRES_PASSWORD: str = "jobpilot_pass"

    # Gmail OAuth2
    GMAIL_CLIENT_ID: str = ""
    GMAIL_CLIENT_SECRET: str = ""
    GMAIL_REDIRECT_URI: str = "https://api.jobpilot.nys.localhost/api/v1/integrations/gmail/callback"

    # Default Tenant ID (Personal Workspace)
    DEFAULT_TENANT_ID: str = "00000000-0000-0000-0000-000000000001"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    SMTP_HOST: str = "klopi-mail"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "JobPilot <noreply@nys.co.id>"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()