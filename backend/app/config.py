"""Settings, read from environment variables or a .env file."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    # Required. The server does not start without a password of 12 characters or more.
    app_password: str = Field(min_length=12)
    session_hours: int = 12
    cookie_secure: bool = False  # set to true when the site is served over HTTPS
    allowed_hosts: str = "localhost,127.0.0.1"

    database_path: str = "documents.db"
    max_upload_mb: int = 20
    max_documents: int = 200
    extract_timeout_seconds: int = 60

    # Written answers from a local Ollama model. Leave ollama_model empty to show
    # the best matching sentences instead.
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = ""
    ollama_timeout_seconds: float = 120

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
