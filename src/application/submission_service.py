import asyncio
import random
from datetime import datetime, timezone

from aiogram import Bot
from aiogram.types import Message
from loguru import logger

from src.config.settings import settings
from src.domain.models import UserTopic
from src.infrastructure.db.repository import UserSessionRepository

_SUBMISSION_REPLY = (
    "Спасибо за выполненное тестовое задание, "
    "мы обязательно его рассмотрим и в любом случае дадим вам обратную связь 🙏"
)

_SUBMISSION_DOMAINS = (
    "youtu.be",
    "youtube.com",
    "drive.google.com",
    "disk.yandex.ru",
    "disk.360.yandex.ru",
    "yadi.sk",
    "cloud.mail.ru",
)


def is_submission(message: Message) -> bool:
    if message.video or message.video_note or message.document or message.audio or message.animation:
        return True
    text = message.text or message.caption or ""
    return any(domain in text for domain in _SUBMISSION_DOMAINS)


async def _delayed_submission_reply(bot: Bot, chat_id: int) -> None:
    delay = random.uniform(
        settings.submission_reply_delay_min_seconds,
        settings.submission_reply_delay_max_seconds,
    )
    await asyncio.sleep(delay)
    try:
        await bot.send_message(chat_id=chat_id, text=_SUBMISSION_REPLY)
    except Exception:
        logger.exception("Failed to send delayed submission reply | chat_id={}", chat_id)


def _final_group_id(vacancy: str) -> int:
    if vacancy == "МОНТАЖЕР":
        return settings.final_group_id_montazher
    return settings.final_group_id_animator


async def handle_submission(
    bot: Bot,
    repo: UserSessionRepository,
    topic: UserTopic,
    trigger_chat_id: int,
    trigger_message_id: int,
    topic_name: str,
) -> None:
    user_id = topic.user_id
    vacancy = topic.vacancy
    old_group_id = topic.group_id
    old_topic_id = topic.topic_id
    final_group_id = _final_group_id(vacancy)

    logger.info(
        "Handling submission | user={} vacancy={} old_group={} old_topic={}",
        user_id, vacancy, old_group_id, old_topic_id,
    )

    # 1. Автоответ кандидату (с задержкой 3-5 минут, в фоне)
    asyncio.create_task(_delayed_submission_reply(bot, trigger_chat_id))

    # 2. Получить порядковый номер и создать топик в финальной группе
    number = await repo.next_submission_number(final_group_id)
    now = datetime.now(timezone.utc).strftime("%d.%m %H:%M")
    numbered_name = f"#{number} {topic_name} {now}"

    try:
        new_topic = await bot.create_forum_topic(chat_id=final_group_id, name=numbered_name)
    except Exception:
        logger.exception("Failed to create final topic | user={} vacancy={}", user_id, vacancy)
        return

    new_topic_id = new_topic.message_thread_id
    logger.info("Final topic created | user={} vacancy={} topic_id={}", user_id, vacancy, new_topic_id)

    # 3. Переслать историю из старого топика в новый
    msg_ids = await repo.get_topic_messages(user_id, vacancy)
    logger.info("Forwarding {} messages | user={} vacancy={}", len(msg_ids), user_id, vacancy)
    for msg_id in msg_ids:
        try:
            await bot.forward_message(
                chat_id=final_group_id,
                from_chat_id=old_group_id,
                message_id=msg_id,
                message_thread_id=new_topic_id,
            )
        except Exception:
            logger.warning("Could not forward msg_id={} | user={} vacancy={}", msg_id, user_id, vacancy)

    # 4. Переслать сам триггер в новый топик
    try:
        await bot.copy_message(
            chat_id=final_group_id,
            from_chat_id=trigger_chat_id,
            message_id=trigger_message_id,
            message_thread_id=new_topic_id,
        )
    except Exception:
        logger.warning("Could not copy trigger | user={} vacancy={}", user_id, vacancy)

    # 5. Удалить старый топик
    try:
        await bot.delete_forum_topic(chat_id=old_group_id, message_thread_id=old_topic_id)
        logger.info("Old topic deleted | group={} topic={}", old_group_id, old_topic_id)
    except Exception:
        logger.warning("Could not delete old topic={} group={}", old_topic_id, old_group_id)

    # 6. Обновить БД
    await repo.update_topic_after_submission(
        user_id=user_id,
        vacancy=vacancy,
        new_group_id=final_group_id,
        new_topic_id=new_topic_id,
    )
    await repo.delete_topic_messages(user_id, vacancy)

    logger.success(
        "Submission done | user={} vacancy={} → final_group={} final_topic={}",
        user_id, vacancy, final_group_id, new_topic_id,
    )
