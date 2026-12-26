"""The one door to every AI model: which one is chosen, what else is on offer, and asking it."""

import logging
import os
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx
from edgevault.client import SecretClient
from edgevault.errors import VaultError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from candidatus.access import Actor, Permission
from candidatus.config import AiChoice, AiProvider, get_ai_settings
from candidatus.errors import AppError
from candidatus.models import AppSetting
from candidatus.schemas import AiChoiceIn, AiOptions, AiProviderOut, Reader
from candidatus.services import audit

_SETTING = "resume_reader"
_LIST_TIMEOUT = 15


@dataclass(frozen=True)
class Answer:
    """What a model replied, and what it cost."""

    text: str
    input_tokens: int
    output_tokens: int
    milliseconds: int


def chosen(db: Session) -> AiChoice:
    """Find the provider and model that read resumes.

    Args:
        db: The current transaction.

    Returns:
        The choice from Settings, or the default in ``ai.yml``.
    """
    ai = get_ai_settings()
    saved = db.get(AppSetting, _SETTING)
    choice = AiChoice.model_validate(saved.value) if saved else ai.default_reader
    # A provider that was removed from the file must not be replaced by a cloud one.
    return choice if choice.provider in ai.providers else ai.local_reader


def reader(db: Session) -> Reader:
    """Describe the chosen model for people who are about to upload.

    Args:
        db: The current transaction.

    Returns:
        Its names, and whether resume text leaves this machine.
    """
    choice = chosen(db)
    provider = get_ai_settings().providers[choice.provider]
    return Reader(provider=provider.name, model=choice.model, cloud=provider.cloud)


def options(db: Session, actor: Actor) -> AiOptions:
    """List the providers to choose from.

    Args:
        db: The current transaction.
        actor: The signed-in administrator.

    Returns:
        The current choice and every provider.
    """
    actor.require(Permission.MANAGE_AI)
    choice = chosen(db)
    return AiOptions(
        provider=choice.provider,
        model=choice.model,
        providers=[
            AiProviderOut(
                id=key, name=item.name, cloud=item.cloud, preferred_models=item.preferred_models
            )
            for key, item in get_ai_settings().providers.items()
        ],
    )


def choose(db: Session, actor: Actor, data: AiChoiceIn) -> None:
    """Change which model reads resumes.

    Args:
        db: The current transaction.
        actor: The signed-in administrator.
        data: The provider and model.

    Raises:
        AppError: If the model is not on offer, or a cloud provider was not confirmed.
    """
    actor.require(Permission.MANAGE_AI)
    provider = _provider(data.provider)
    if provider.cloud and not data.allow_cloud:
        raise AppError(f"Confirm that resume text may be sent to {provider.name}.")
    if data.model not in models(actor, data.provider):
        raise AppError(f"{provider.name} does not offer {data.model}.")
    before = chosen(db).model_dump()
    after = {"provider": data.provider, "model": data.model}
    db.execute(
        insert(AppSetting)
        .values(name=_SETTING, value=after)
        .on_conflict_do_update(index_elements=[AppSetting.name], set_={"value": after})
    )
    audit.record(db, actor, "updated", "ai", changes=audit.difference(before, after))


def _provider(provider_id: str) -> AiProvider:
    """Find a provider."""
    provider = get_ai_settings().providers.get(provider_id)
    if provider is None:
        raise AppError("That AI provider does not exist.")
    return provider


def models(actor: Actor, provider_id: str) -> list[str]:
    """Ask a provider which models it offers right now.

    Args:
        actor: The signed-in administrator.
        provider_id: Which provider.

    Returns:
        Model ids in alphabetical order.

    Raises:
        AppError: If the provider cannot be reached or refuses.
    """
    actor.require(Permission.MANAGE_AI)
    provider = _provider(provider_id)
    headers = {}
    if provider.key:
        key = _key(provider)
        headers = (
            {"x-api-key": key, "anthropic-version": "2023-06-01"}
            if provider.route == "anthropic"
            else {"Authorization": f"Bearer {key}"}
        )
    try:
        reply = httpx.get(provider.models_url, headers=headers, timeout=_LIST_TIMEOUT)
        reply.raise_for_status()
        body = reply.json()
    except (httpx.HTTPError, ValueError) as error:
        raise AppError(f"{provider.name} did not list its models. Is it running?") from error
    rows = body["data"] if isinstance(body, dict) else body
    return sorted((str(row["id"]).removeprefix("models/") for row in rows), key=str.casefold)


@lru_cache
def _vault_key(name: str) -> str:
    """Read a key from the vault once per run."""
    ai = get_ai_settings()
    if not (ai.has_vault and ai.vault_url and ai.vault_token):
        raise AppError("Cloud providers need the key vault. See “AI providers” in the README.")
    try:
        with SecretClient(ai.vault_url, ai.vault_token.get_secret_value()) as vault:
            return str(vault.get(ai.vault_context, name).value)
    except VaultError as error:
        raise AppError(
            f"The key {ai.vault_context}/{name} could not be read from the vault."
        ) from error


def _key(provider: AiProvider) -> str:
    """Find a provider's key. Local servers accept any."""
    return _vault_key(provider.key) if provider.key else "local"


@lru_cache
def _gateway() -> Any:  # noqa: ANN401 - LiteLLM has no usable types
    """Load LiteLLM on first use; it takes seconds. Keeps it from calling home or logging text."""
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    import litellm  # noqa: PLC0415 - see above

    litellm.telemetry = False
    litellm.suppress_debug_info = True
    litellm.drop_params = True
    for name in ("LiteLLM", "httpx"):
        logging.getLogger(name).setLevel(logging.ERROR)
    return litellm


def ask(choice: AiChoice, system: str, content: str, schema: dict[str, Any]) -> Answer:
    """Ask a model for an answer that follows a JSON schema.

    Args:
        choice: The provider and model.
        system: Instructions.
        content: The untrusted text to work on.
        schema: The shape of the answer.

    Returns:
        The answer; the caller must still validate it.

    Raises:
        AppError: If the model cannot be reached or stops halfway.
    """
    ai = get_ai_settings()
    provider = _provider(choice.provider)
    key = _key(provider)
    litellm = _gateway()
    started = time.perf_counter()
    try:
        reply = litellm.completion(
            model=f"{provider.route}/{choice.model}",
            api_base=provider.base_url,
            api_key=key,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema},
            },
            max_tokens=ai.max_output_tokens,
            timeout=ai.timeout_seconds,
            num_retries=ai.retries,
            **provider.options,
        )
    except Exception as error:
        # The provider's own message may repeat the resume, so only its kind is logged.
        logging.getLogger("candidatus").warning("AI request failed: %s", type(error).__name__)
        raise AppError(
            f"{provider.name} could not answer ({type(error).__name__}). "
            "Check that it is running, then try again."
        ) from error
    result = reply.choices[0]
    if result.finish_reason == "length":
        raise AppError("The resume is too long for this model. Choose another one in Settings.")
    return Answer(
        text=result.message.content or "",
        input_tokens=reply.usage.prompt_tokens,
        output_tokens=reply.usage.completion_tokens,
        milliseconds=round((time.perf_counter() - started) * 1000),
    )
