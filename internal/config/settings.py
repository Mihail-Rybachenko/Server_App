from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from psycopg.conninfo import make_conninfo


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """OS environment variables take precedence over the local .env file."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        str_strip_whitespace=True,
    )

    app_name: str = Field(default="Event Ticketing API", min_length=1)
    app_version: str = Field(default="1.0.0", min_length=1)
    app_env: Literal["development", "test", "production"] = "development"
    http_host: str = Field(default="127.0.0.1", min_length=1)
    http_port: int = Field(default=8000, ge=1, le=65535)

    db_host: str = Field(min_length=1)
    db_port: int = Field(ge=1, le=65535)
    db_user: str = Field(min_length=1)
    db_password: str = Field(min_length=1)
    db_name: str = Field(min_length=1)
    db_max_conns: int = Field(default=10, ge=1)

    jwt_secret: SecretStr = Field(min_length=32)
    jwt_ttl: int = Field(default=3600, ge=1, le=86400)

    @field_validator("jwt_secret")
    @classmethod
    def real_secret(cls, value: SecretStr):
        if value.get_secret_value().startswith(("replace_", "change_me")):
            raise ValueError("Set a generated JWT_SECRET in the environment")
        return value

    @property
    def database_dsn(self) -> str:
        """Build a PostgreSQL DSN with correctly escaped values."""
        return make_conninfo(
            host=self.db_host,
            port=self.db_port,
            user=self.db_user,
            password=self.db_password,
            dbname=self.db_name,
            connect_timeout=3,
        )
