from uuid import UUID

from ..errors import InvalidInput
from ..models import Conversation, ConversationOverview, Feedback, Message, ToolCallLog
from ..repositories import ConversationRepo


class ConversationService:
    def __init__(self, repo: ConversationRepo, user_id: UUID | None):
        self.repo = repo
        self.user_id = user_id

    async def start(self, title: str = "New chat") -> Conversation:
        return await self.repo.create(_title(title))

    async def get(self, conversation_id: UUID) -> Conversation:
        return await self.repo.get(conversation_id)

    async def list_mine(self, limit: int = 50) -> list[ConversationOverview]:
        return await self.repo.list_overview(self.user_id, limit, 0)

    async def transcript(self, conversation_id: UUID) -> list[Message]:
        return await self.repo.messages(conversation_id)

    async def rename(self, conversation_id: UUID, title: str) -> Conversation:
        return await self.repo.update(conversation_id, title=_title(title))

    async def delete(self, conversation_id: UUID) -> None:
        await self.repo.delete(conversation_id)

    async def set_current_restaurant(self, conversation_id: UUID, restaurant_id: UUID | None) -> Conversation:
        if restaurant_id is None:
            return await self.repo.update(conversation_id, clear_restaurant=True)
        return await self.repo.update(conversation_id, current_restaurant_id=restaurant_id)

    async def log_user_message(self, conversation_id: UUID, content: str) -> Message:
        return await self.repo.add_message(conversation_id, "user", content, None)

    async def log_assistant_message(self, conversation_id: UUID, content: str,
                                    tool_calls: list[ToolCallLog]) -> Message:
        return await self.repo.add_message(conversation_id, "assistant", content, tool_calls)

    async def feedback(self, message_id: UUID, helpful: bool, comment: str | None = None) -> Feedback:
        return await self.repo.set_feedback(message_id, helpful, (comment or "").strip() or None)


def _title(title: str) -> str:
    title = " ".join(title.split())[:120]
    if not title:
        raise InvalidInput("Title is empty")
    return title
