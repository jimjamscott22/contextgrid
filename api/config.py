"""
Configuration management for ContextGrid API server.
Handles environment variables and provides sensible defaults.
"""

import os
import ipaddress
from typing import Optional, List, Tuple
from pathlib import Path
from dotenv import load_dotenv
import sys

# Add src to python path to allow importing src.utils
src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))
from src.utils.paths import get_base_dir
from src.utils.request_guard import allowed_hosts_from_env

# Load environment variables from .env file if it exists
BASE_DIR = get_base_dir()
ENV_FILE = BASE_DIR / ".env"

if ENV_FILE.exists():
    load_dotenv(ENV_FILE)


class Config:
    """Configuration class for API server and database connection."""
    
    # API Server Configuration
    API_HOST: str = os.getenv("API_HOST", "127.0.0.1")
    API_PORT: int = int(os.getenv("API_PORT", "8003"))
    
    # Database Configuration
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("DB_PORT", "3306"))
    DB_NAME: str = os.getenv("DB_NAME", "contextgrid")
    DB_USER: str = os.getenv("DB_USER", "root")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")
    
    # Connection Pool Configuration
    DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "5"))
    DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))

    # File Storage
    UPLOADS_DIR: Path = Path(os.getenv("UPLOADS_DIR", str(Path.home() / ".contextgrid" / "uploads")))

    # Security
    ALLOWED_ORIGINS: List[str] = [
        o.strip()
        for o in os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:8003,http://127.0.0.1:8003",
        ).split(",")
        if o.strip()
    ]
    # Hostnames accepted besides localhost and IP addresses (DNS rebinding guard).
    ALLOWED_HOSTS: List[str] = allowed_hosts_from_env()
    MAX_UPLOAD_BYTES: int = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))   # 10 MB
    MAX_README_BYTES: int = int(os.getenv("MAX_README_BYTES", str(1 * 1024 * 1024)))    # 1 MB

    # Optional shared secret for API and upload routes (unset = no auth, local default).
    API_TOKEN: Optional[str] = os.getenv("API_TOKEN") or None

    # Optional GitHub token for the repo preview (private repos / higher rate
    # limits). Server-side only: never logged or returned to clients.
    GITHUB_TOKEN: Optional[str] = os.getenv("GITHUB_TOKEN") or None

    @classmethod
    def is_loopback_bind_host(cls, host: str) -> bool:
        """
        Return True when the API bind host is restricted to loopback-only addresses.

        ``0.0.0.0`` and bare interface IPs are treated as non-loopback because they
        accept connections from other machines on the network.
        """
        normalized = host.strip().lower()
        if normalized in ("localhost", "127.0.0.1", "::1"):
            return True
        try:
            parsed = ipaddress.ip_address(normalized)
        except ValueError:
            return False
        return bool(parsed.is_loopback)

    @classmethod
    def get_database_url(cls) -> str:
        """
        Construct database connection URL.
        
        Returns:
            Database URL in format: mysql+pymysql://user:password@host:port/database
        """
        return f"mysql+pymysql://{cls.DB_USER}:{cls.DB_PASSWORD}@{cls.DB_HOST}:{cls.DB_PORT}/{cls.DB_NAME}"
    
    @classmethod
    def validate(cls) -> Tuple[bool, Optional[str]]:
        """
        Validate configuration settings.
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not cls.DB_PASSWORD:
            return False, "DB_PASSWORD is required but not set"
        
        if not cls.DB_USER:
            return False, "DB_USER is required but not set"

        if not cls.is_loopback_bind_host(cls.API_HOST) and not cls.API_TOKEN:
            return (
                False,
                "API_TOKEN is required when API_HOST binds to a non-loopback address "
                f"({cls.API_HOST}). Set API_TOKEN in .env or bind to 127.0.0.1.",
            )
        
        return True, None


# Global config instance
config = Config()
