"""Configuration from the environment. Read once at import.

Every knob the deployment sets lives here, so a reader can see the whole
surface in one place. Nothing in this module is secret by itself; secrets
(DATABASE_URL's password, FIN_MASTER_KEYS, SMTP_PASSWORD) are read from the
environment and never logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "").strip() or default)
    except ValueError:
        return default


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return url
    # The older variables, so an existing .env keeps working.
    host = os.environ.get("DB_HOST", "localhost")
    port = os.environ.get("DB_PORT", "5432")
    name = os.environ.get("POSTGRES_DB", "finances")
    user = os.environ.get("POSTGRES_USER", "finances")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    from urllib.parse import quote

    return f"postgresql://{quote(user)}:{quote(password)}@{host}:{port}/{name}"


@dataclass
class Settings:
    database_url: str = field(default_factory=_database_url)

    # --- Sessions ---
    # Secure cookies need HTTPS; only local HTTP development turns this off.
    cookie_secure: bool = field(default_factory=lambda: _bool("COOKIE_SECURE", True))
    # Scope the cookie to this app when it shares a hostname with others.
    cookie_path: str = field(default_factory=lambda: os.environ.get("COOKIE_PATH", "/"))
    session_ttl_days: int = field(default_factory=lambda: _int("SESSION_TTL_DAYS", 30))
    session_idle_days: int = field(default_factory=lambda: _int("SESSION_IDLE_DAYS", 14))
    # How many reverse proxies in front of the API append to X-Forwarded-For.
    # 0 trusts none of it. Behind the ingress and the web nginx it is 2.
    forwarded_hops: int = field(default_factory=lambda: _int("FORWARDED_HOPS", 0))

    # --- Files ---
    # Statements uploaded in the app are kept here (one file per card, the
    # newest upload wins), and "Scan imports" parses whatever is in it.
    imports_dir: str = field(
        default_factory=lambda: os.environ.get(
            "IMPORTS_DIR", os.environ.get("TRANSACTION_DATA_PATH", "./data/imports")
        )
    )
    backup_dir: str = field(default_factory=lambda: os.environ.get("BACKUP_DIR", "./data/backups"))

    # --- Background work, all in the one API process ---
    scheduler_enabled: bool = field(default_factory=lambda: _bool("SCHEDULER_ENABLED", True))
    # IANA name; places the overnight AI window, the backup hour and the daily
    # SimpleFIN fetch. An admin can override it in Settings (general.timezone);
    # this is then only the default.
    timezone: str = field(default_factory=lambda: os.environ.get("TIMEZONE", "UTC"))

    # --- SimpleFIN (automatic card transactions) ---
    # Local hour (TIMEZONE) of the daily fetch. Connections themselves are
    # added in the app (Settings > Linked accounts); with none, the job is a
    # no-op.
    simplefin_sync_hour: int = field(default_factory=lambda: _int("SIMPLEFIN_SYNC_HOUR", 5))
    simplefin_sync_minute: int = 20

    # --- Phone notifications (notify.py) ---
    # The ntfy server. Each person turns notifications on in Settings > Account
    # and subscribes to the private topic it shows them.
    ntfy_url: str = field(default_factory=lambda: os.environ.get("NTFY_URL", "").strip() or "https://ntfy.sh")
    # The app as a phone reaches it (https://host/finances/): a tapped
    # notification opens Categorize. Optional.
    finances_link: str = field(default_factory=lambda: os.environ.get("FINANCES_LINK", ""))

    def __post_init__(self):
        # What the deployment set, for when an admin's override is cleared.
        self.deploy_timezone = self.timezone
        self.deploy_sync_hour = self.simplefin_sync_hour
        self.deploy_sync_minute = self.simplefin_sync_minute

    # --- Demo mode: generated household, no outbound calls, nightly reset ---
    demo: bool = field(default_factory=lambda: _bool("DEMO", False))
    demo_password: str = field(default_factory=lambda: os.environ.get("DEMO_PASSWORD", ""))

    # --- Versions and updates (updates.py) ---
    version: str = field(default_factory=lambda: os.environ.get("APP_VERSION", "dev"))  # set in the image
    updater_url: str = field(default_factory=lambda: os.environ.get("FINANCES_UPDATER_URL", ""))
    updater_token: str = field(default_factory=lambda: os.environ.get("FINANCES_UPDATER_TOKEN", ""))
    # How this install is updated by hand; {version} is filled in.
    update_command: str = field(default_factory=lambda: os.environ.get("FINANCES_UPDATE_COMMAND", ""))

    # Only for local development against the Vite dev server.
    cors_origins: list[str] = field(
        default_factory=lambda: [
            o.strip() for o in os.environ.get("CORS_ALLOW_ORIGINS", "").split(",") if o.strip()
        ]
    )


settings = Settings()


def reload() -> Settings:
    """Re-read the environment (tests)."""
    global settings
    settings = Settings()
    return settings
