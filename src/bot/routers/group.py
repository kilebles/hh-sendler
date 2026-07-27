from aiogram import Bot, F, Router
from aiogram.types import Message
from loguru import logger

from src.config.settings import settings
from src.infrastructure.db.repository import UserSessionRepository

router = Router(name="group")

_GROUP_IDS = {
    settings.animator_group_id,
    settings.montazher_group_id,
    settings.final_group_id_animator,
    settings.final_group_id_montazher,
}


@router.message(F.chat.id.in_(_GROUP_IDS))
async def handle_group_message(
    message: Message, bot: Bot, repo: UserSessionRepository
) -> None:
    if message.message_thread_id is None:
        logger.debug("Group message outside topic, skipping | chat={}", message.chat.id)
        return

    if message.from_user is None:
        logger.debug("System message in topic={}, skipping", message.message_thread_id)
        return

    if message.from_user.is_bot:
        logger.debug("Bot message in topic={}, skipping", message.message_thread_id)
        return

    group_id = message.chat.id
    topic_id = message.message_thread_id
    sender = message.from_user.username or str(message.from_user.id)

    logger.debug("Group message | group={} topic={} from={} type={}", group_id, topic_id, sender, message.content_type)

    user_topic = await repo.get_topic_by_group(group_id, topic_id)
    if user_topic is None:
        logger.warning("No topic found | group={} topic={}", group_id, topic_id)
        return

    try:
        await bot.copy_message(
            chat_id=user_topic.user_id,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
        )
        logger.info("Reply forwarded | topic={} → user={} from={}", topic_id, user_topic.user_id, sender)
    except Exception:
        logger.exception("Failed to forward reply | user={} topic={}", user_topic.user_id, topic_id)
