from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # development | test | production
    # Supabase example: postgresql+psycopg://user:pass@host:5432/postgres
    database_url: str = "sqlite:///./dev.db"
    jwt_secret: str = _DEV_SECRET
    access_token_minutes: int = 30
    vendor_document_retention_days: int = 0  # delete rejected seller documents this many days after review; 0 keeps everything
    require_staff_mfa: bool | None = None  # platform staff must have authenticator sign-in on; None = on in production only
    platform_domain: str = "localhost"
    cors_origins: str = "http://localhost:3000"
    # Daraja (M-Pesa). Platform-level sandbox credentials for now; per-tenant credentials need encrypted storage first.
    unpaid_order_hold_minutes: int = 120  # how long an unpaid order keeps its stock reserved
    worker_interval_seconds: int = 60
    log_level: str = "INFO"  # DEBUG, INFO, WARNING or ERROR
    log_sql: bool = False  # true prints every SQL statement (very noisy; for debugging)
    ops_alert_email: str = ""  # who is emailed (at most hourly) when the background worker has errors or payments needing review
    mpesa_env: str = "sandbox"  # sandbox | production
    mpesa_consumer_key: str = ""
    mpesa_consumer_secret: str = ""
    mpesa_shortcode: str = "174379"  # Daraja sandbox default
    mpesa_passkey: str = ""
    mpesa_callback_base_url: str = ""  # public https URL of this API, e.g. https://api.example.com
    mpesa_callback_secret: str = ""  # master secret; each shop's callback URL carries a secret derived from it
    # Comma-separated IPs/CIDRs Safaricom calls from (get them from Safaricom for your environment). Empty = not checked.
    mpesa_callback_allowed_ips: str = ""
    # Automatic seller payouts (Daraja B2C). Off by default. Needs a B2C shortcode, an initiator, and its encrypted security credential
    # from Safaricom. A shop must also be switched on by the platform team (tenant setting "b2c_enabled").
    mpesa_b2c_enabled: bool = False
    mpesa_b2c_shortcode: str = ""
    mpesa_initiator_name: str = ""
    mpesa_security_credential: str = ""
    b2c_max_payout_minor: int = 15_000_000  # KES 150,000 per payout
    b2c_daily_cap_minor: int = 50_000_000  # KES 500,000 per shop per day

    # Account email. "console" logs messages instead of sending (development only); "smtp" sends for real.
    web_base_url: str = "http://localhost:3000"  # used to build links inside emails
    email_provider: str = "console"  # console | smtp | resend (SendGrid, Mailgun, Brevo etc. work through smtp)
    resend_api_key: str = ""
    sales_notify_email: str = ""  # gets a note when the website contact form is used; empty = no note
    secrets_key: str = ""  # encrypts stored authenticator keys; any long random string. Empty = stored as plain text (development only)
    email_from: str = "no-reply@localhost"
    # Text messages for phone verification. "console" logs the code (development only); "africastalking" sends for real.
    sms_provider: str = "console"  # console | africastalking
    at_username: str = ""  # "sandbox" uses Africa's Talking's test environment
    at_api_key: str = ""
    at_sender_id: str = ""  # optional approved sender name
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""

    # AI. "none" switches every AI feature off with a clear message; "mock" is a deterministic stand-in for development
    # and tests; "openai_compatible" calls any OpenAI-style /chat/completions endpoint (OpenAI, Gemini's compatible endpoint, etc.).
    ai_provider: str = "none"  # none | mock | openai_compatible
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = ""
    ai_model: str = ""
    redis_url: str = ""  # shared rate-limit counters across API instances; empty keeps per-instance counters
    trusted_proxy_hops: int = 0  # proxies in front of the API that append to X-Forwarded-For (0 = ignore the header)
    ai_vision: bool = False  # the configured model accepts pictures; photo analysis stays off until this is set
    ai_timeout_seconds: int = 20
    ai_max_output_tokens: int = 800
    ai_default_monthly_requests: int = 50  # used when a plan does not set `ai_requests_per_month`
    ai_price_input_micros_per_million: int = 0  # USD millionths per million input tokens, for cost estimates
    ai_price_output_micros_per_million: int = 0

    tls_ask_secret: str = ""  # lets the reverse proxy ask "may I get a certificate for this host?" (Caddy on-demand TLS). Empty = that endpoint is off
    require_tenant_approval: bool = False  # when true, a store cannot be published until platform staff approve it

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def staff_mfa_required(self) -> bool:
        return self.environment == "production" if self.require_staff_mfa is None else self.require_staff_mfa

    @model_validator(mode="after")
    def _require_real_secret_in_production(self) -> "Settings":
        if self.environment == "production":
            if self.jwt_secret == _DEV_SECRET or len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must be set to a strong value (32+ chars) in production")
            if self.email_provider == "smtp" and not self.smtp_host:
                raise ValueError("SMTP_HOST is required when EMAIL_PROVIDER=smtp")
            if self.sms_provider == "africastalking" and not (self.at_username and self.at_api_key):
                raise ValueError("AT_USERNAME and AT_API_KEY are required when SMS_PROVIDER=africastalking")
            if self.email_provider == "resend" and not self.resend_api_key:
                raise ValueError("RESEND_API_KEY is required when EMAIL_PROVIDER=resend")
            if len(self.secrets_key) < 32:
                raise ValueError("SECRETS_KEY (32+ chars) is required in production to encrypt authenticator keys")
            if self.ai_provider == "mock":
                raise ValueError("AI_PROVIDER=mock is for development and tests only")
            if self.ai_provider == "openai_compatible" and not (self.ai_api_key and self.ai_model):
                raise ValueError("AI_API_KEY and AI_MODEL are required when AI_PROVIDER=openai_compatible")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
