from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables or backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "nrt API"
    database_url: str = "postgresql+psycopg://provena:provena@localhost:5432/provena"
    jwt_secret: str = "change-me"  # any long random string in production
    access_token_ttl_minutes: int = 60
    allowed_email_domain: str = "university.edu"  # FR-003
    starting_balance: int = 100  # FR-011
    verification_code_ttl_minutes: int = 15
    transfer_confirmation_ttl_minutes: int = 5  # FR-019: how long a preview can be confirmed
    smtp_host: str | None = None  # unset = local development codes in server logs
    smtp_port: int = 587
    smtp_starttls: bool = True
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "nrt@localhost"
    storage_dir: str = "storage"  # local stand-in for object storage
    cors_origins: list[str] = ["http://localhost:5173"]


settings = Settings()
