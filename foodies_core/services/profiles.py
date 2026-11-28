from uuid import UUID

from ..errors import InvalidInput
from ..models import Profile
from ..repositories import ProfileRepo


class ProfileService:
    def __init__(self, repo: ProfileRepo, user_id: UUID | None):
        self.repo = repo
        self.user_id = user_id

    async def me(self) -> Profile:
        return await self.repo.get(self.user_id)

    async def update_me(self, display_name: str | None = None, locale: str | None = None) -> Profile:
        if display_name is not None:
            display_name = " ".join(display_name.split())
            if not display_name or len(display_name) > 80:
                raise InvalidInput("Display name must be 1–80 characters")
        if locale is not None and locale not in ("en", "ar"):
            raise InvalidInput("Locale must be 'en' or 'ar'")
        if display_name is None and locale is None:
            return await self.me()
        return await self.repo.update(self.user_id, display_name=display_name, locale=locale)
