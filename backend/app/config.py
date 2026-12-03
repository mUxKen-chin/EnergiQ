from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_SECRET_MARKERS = ('CHANGE-ME', 'REPLACE_WITH', 'CHANGE_ME')


class Settings(BaseSettings):
    """Runtime configuration loaded from the project-root .env file.

    Secrets have no usable defaults: the application refuses to start without a
    database URL and a strong SECRET_KEY instead of silently using insecure values.
    """

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / '.env', extra='ignore'
    )

    database_url: str
    secret_key: str
    frontend_url: str = 'http://localhost:3000'
    cookie_secure: bool = False
    admin_email: str = 'admin@energiq.com'
    admin_password: str = ''

    # Bill retrieval / upload
    lesco_api_timeout: int = 75  # seconds; applies to both LESCO and FESCO portal navigation
    upload_max_mb: int = 10
    # Interactive retrieval (the user types the portal's picture code)
    max_portal_sessions: int = 3       # portal sessions open at the same time (one per user)
    portal_session_minutes: int = 3    # a session closes after this long without activity
    portal_captcha_attempts: int = 5   # wrong picture codes allowed per session

    # Email (OTP delivery)
    smtp_host: str = ''
    smtp_port: int = 587
    smtp_username: str = ''
    smtp_password: str = ''
    smtp_from_email: str = ''
    smtp_use_tls: bool = True
    # Address(es) shown to users for help (emails, Help page), comma-separated.
    # Defaults to the sending address.
    support_email: str = ''

    # Token lifetimes
    access_token_minutes: int = 15
    refresh_token_days: int = 7

    @field_validator('secret_key')
    @classmethod
    def strong_secret(cls, value: str) -> str:
        if len(value) < 32 or any(marker in value for marker in INSECURE_SECRET_MARKERS):
            raise ValueError(
                'SECRET_KEY must be a random value of at least 32 characters. '
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        return value

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from_email)

    @property
    def support_contacts(self) -> list[str]:
        listed = [x.strip() for x in self.support_email.split(',') if x.strip()]
        return listed or [self.smtp_from_email or self.admin_email]

    @property
    def support_contact(self) -> str:
        """Human-readable form, e.g. 'a@x.com or b@y.com'."""
        return ' or '.join(self.support_contacts)

    @property
    def allowed_origins(self) -> list[str]:
        origins = {self.frontend_url.rstrip('/'), 'http://localhost:3000', 'http://127.0.0.1:3000'}
        return sorted(origins)


settings = Settings()
