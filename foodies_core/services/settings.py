from uuid import UUID

from ..errors import InvalidInput
from ..models import AgentSettings, AgentSettingsPatch, Provider, ProviderKeyStatus
from ..repositories import SettingsRepo

PLATFORM_PROVIDER = "openrouter"  # its key comes from the agent's environment, never from Vault


class SettingsService:
    """Admin JWT for update/keys; the service-role facade for `get` at chat time and for `get_key`."""

    def __init__(self, repo: SettingsRepo, user_id: UUID | None):
        self.repo = repo
        self.user_id = user_id

    async def get(self) -> AgentSettings:
        return await self.repo.get()

    async def update(self, patch: AgentSettingsPatch) -> AgentSettings:
        changes = patch.model_dump(exclude_unset=True)
        if not changes:
            return await self.repo.get()
        provider = changes.get("provider")
        if provider and provider != PLATFORM_PROVIDER:
            status = {k.provider: k.has_key for k in await self.repo.key_status()}
            if not status.get(provider):
                raise InvalidInput(f"Add an API key for {provider} before selecting it")
        return await self.repo.update(changes, self.user_id)

    async def key_status(self) -> list[ProviderKeyStatus]:
        return await self.repo.key_status()

    async def set_key(self, provider: Provider, api_key: str) -> None:
        if provider == PLATFORM_PROVIDER:
            raise InvalidInput("The OpenRouter key is provided by the platform")
        if not api_key.strip():
            raise InvalidInput("API key is empty")
        await self.repo.set_key(provider, api_key.strip())

    async def delete_key(self, provider: Provider) -> None:
        if provider == PLATFORM_PROVIDER:
            raise InvalidInput("The OpenRouter key is provided by the platform")
        await self.repo.delete_key(provider)

    async def get_key(self, provider: Provider) -> str | None:
        return await self.repo.get_key(provider)
