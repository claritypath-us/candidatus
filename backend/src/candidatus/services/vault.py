"""Reading keys from the vault."""

from functools import lru_cache

from edgevault.client import SecretClient
from edgevault.errors import VaultError

from candidatus.config import get_ai_settings
from candidatus.errors import AppError


@lru_cache
def read(name: str) -> str:
    """Read a key from this app's part of the vault, once per run.

    Args:
        name: The key's name.

    Returns:
        Its value.

    Raises:
        AppError: If there is no vault, or it does not have the key.
    """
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
