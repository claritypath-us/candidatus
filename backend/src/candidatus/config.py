"""Typed settings, read from one YAML file per environment."""

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr

CONFIG_DIR = Path(
    os.environ.get("CANDIDATUS_CONFIG_DIR", Path(__file__).resolve().parents[3] / "config")
)
_VARIABLE = re.compile(r"\$\{(\w+)(?::-([^}]*))?\}")


class _Section(BaseModel):
    """A config section that rejects misspelled keys."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerSettings(_Section):
    """Where the app listens and what it serves."""

    host: str
    port: int
    public_url: str = Field(description="Where browsers reach the app, without its path.")
    base_path: str = Field(pattern=r"^/[\w-]+$")
    static_dir: Path | None
    api_docs: bool = Field(description="Serve the interactive API pages.")


class DatabaseSettings(_Section):
    """How to reach PostgreSQL."""

    url: str
    password_file: str | None
    pool_size: int = Field(ge=1)
    prepared_statements: bool

    def password(self) -> str | None:
        """Read the password from its file, if one is configured.

        Returns:
            The password, or None when the URL carries it.
        """
        if not self.password_file:
            return None
        path = Path(self.password_file)
        if not path.is_absolute():
            path = CONFIG_DIR / path
        return path.read_text(encoding="utf-8").strip()


class GoogleSettings(_Section):
    """Signing in with Google. The id and secret come from here or, if empty, from the vault."""

    authorize_url: str
    token_url: str
    client_id: str | None
    client_secret: SecretStr | None
    client_id_key: str
    client_secret_key: str


class AuthSettings(_Section):
    """Session and sign-in limits."""

    cookie_name: str
    cookie_secure: bool
    idle_hours: int = Field(ge=1)
    max_days: int = Field(ge=1)
    link_minutes: int = Field(ge=1)
    google: GoogleSettings


class SearchSettings(_Section):
    """Search language and page sizes."""

    language: str = Field(pattern=r"^\w+$")
    page_size: int = Field(ge=1)
    max_page_size: int = Field(ge=1)


class ExportSettings(_Section):
    """Export limits."""

    max_rows: int = Field(ge=1)


class ResumeSettings(_Section):
    """Limits for uploaded resumes."""

    worker: bool = Field(description="Read waiting resumes in this process.")
    max_megabytes: int = Field(ge=1)
    max_pages: int = Field(ge=1)
    max_attempts: int = Field(ge=1)


class AttachmentSettings(_Section):
    """Limits for files on notes, logged contact and slates."""

    max_megabytes: int = Field(ge=1)


class ImportSettings(_Section):
    """Limits for ZIP archives and spreadsheets."""

    max_zip_megabytes: int = Field(ge=1)
    max_files: int = Field(ge=1)
    max_rows: int = Field(ge=1)


class LoggingSettings(_Section):
    """Log output."""

    level: str


class Settings(_Section):
    """Everything the app can be configured with."""

    environment: str
    server: ServerSettings
    database: DatabaseSettings
    auth: AuthSettings
    search: SearchSettings
    export: ExportSettings
    resumes: ResumeSettings
    attachments: AttachmentSettings
    imports: ImportSettings
    logging: LoggingSettings


class AiProvider(_Section):
    """A place that runs AI models."""

    name: str
    cloud: bool = Field(description="True if text sent to it leaves this machine.")
    route: str = Field(description="LiteLLM's name for the provider.")
    base_url: str | None = None
    models_url: str
    embeddings_url: str | None = Field(default=None, description="Makes vectors, OpenAI style.")
    key: str | None = Field(default=None, description="Name of its key in the vault.")
    preferred_models: list[str] = Field(default=[], description="Listed first in Settings.")
    parallel: int = Field(default=1, ge=1, description="Resumes to send at the same time.")
    options: dict[str, Any] = {}


class AiChoice(_Section):
    """The provider and model for a task."""

    provider: str
    model: str


class EmbedderSettings(_Section):
    """The model behind searching by meaning, and how close a match must be."""

    provider: str
    model: str
    min_similarity: float = Field(ge=0, le=1)
    max_drop: float = Field(ge=0, le=1, description="How far below the best match others may be.")


class AiSettings(_Section):
    """AI providers, the vault that holds their keys, and limits."""

    vault_url: str | None
    vault_token: SecretStr | None
    vault_context: str
    resume_reader: AiChoice
    local_reader: AiChoice
    embedder: EmbedderSettings
    timeout_seconds: int = Field(ge=1)
    retries: int = Field(ge=0)
    max_input_characters: int = Field(ge=1000)
    max_output_tokens: int = Field(ge=500)
    providers: dict[str, AiProvider]

    @property
    def has_vault(self) -> bool:
        """Say whether cloud keys can be fetched."""
        return bool(self.vault_url and self.vault_token and self.vault_token.get_secret_value())

    @property
    def default_reader(self) -> AiChoice:
        """The model that reads resumes until someone chooses one in Settings."""
        needs_key = self.providers[self.resume_reader.provider].key
        return self.local_reader if needs_key and not self.has_vault else self.resume_reader


def _expand(text: str) -> str:
    """Replace ``${NAME}`` and ``${NAME:-default}`` with environment values.

    Args:
        text: Raw YAML text.

    Returns:
        The text with every variable filled in.

    Raises:
        RuntimeError: If a variable without a default is not set.
    """

    def value(match: re.Match[str]) -> str:
        """Look up one variable."""
        name, default = match.group(1), match.group(2)
        found = os.environ.get(name) or default
        if found is None:
            raise RuntimeError(f"Set the environment variable {name}; the config file needs it.")
        return found

    return _VARIABLE.sub(value, text)


def read_yaml(name: str) -> dict[str, Any]:
    """Read a YAML file from the config folder.

    Args:
        name: File name inside the config folder.

    Returns:
        The parsed mapping.
    """
    data = yaml.safe_load(_expand((CONFIG_DIR / name).read_text(encoding="utf-8")))
    return dict(data)


@lru_cache
def get_settings() -> Settings:
    """Load the settings for the environment named by ``CANDIDATUS_ENV``.

    Returns:
        The settings, cached for the life of the process.
    """
    return Settings.model_validate(read_yaml(f"{os.environ.get('CANDIDATUS_ENV', 'local')}.yml"))


@lru_cache
def get_ai_settings() -> AiSettings:
    """Load the AI providers and limits from ``ai.yml``.

    Returns:
        The settings, cached for the life of the process.
    """
    return AiSettings.model_validate(read_yaml("ai.yml"))
