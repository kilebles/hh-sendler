import asyncio

from loguru import logger

from src.config.settings import settings
from src.infrastructure.db.repository import HHReplyRepository
from src.infrastructure.hh.client import HHClient


def _normalize(text: str) -> str:
    return text.upper().replace("Ё", "Е")


def _pick_reply_text(vacancy_name: str) -> str:
    name = _normalize(vacancy_name)
    if "АНИМАТОР" in name:
        return settings.hh_auto_reply_text_animator
    if "МОНТАЖЕР" in name:
        return settings.hh_auto_reply_text_montazher
    return settings.hh_auto_reply_text_animator


async def run(hh: HHClient, repo: HHReplyRepository) -> None:
    logger.info("HH worker started, polling every {}s", settings.hh_poll_interval_seconds)
    while True:
        try:
            await _poll(hh, repo)
        except Exception:
            logger.exception("HH worker poll error")
        await asyncio.sleep(settings.hh_poll_interval_seconds)


async def _poll(hh: HHClient, repo: HHReplyRepository) -> None:
    vacancies = await hh.get_active_vacancies()
    new_count = 0

    for vacancy in vacancies.items:
        negotiations = await hh.get_negotiations(vacancy.id)

        for neg in negotiations.items:
            if await repo.is_replied(neg.id):
                logger.debug("HH negotiation {} already replied, skipping", neg.id)
                continue

            messages = await hh.get_messages(neg.id)
            has_applicant_message = any(
                m.author.get("participant_type") == "applicant"
                for m in messages.items
            )
            if not has_applicant_message:
                logger.debug("HH negotiation {} has no applicant messages yet", neg.id)
                continue

            if not await repo.claim(neg.id):
                logger.debug("HH negotiation {} claimed concurrently, skipping", neg.id)
                continue

            reply_text = _pick_reply_text(vacancy.name)
            try:
                await hh.send_message(neg.id, reply_text)
            except Exception:
                await repo.unclaim(neg.id)
                raise

            new_count += 1
            logger.info(
                "HH auto-reply sent | negotiation_id={} vacancy={}",
                neg.id, vacancy.name,
            )

    if new_count == 0:
        logger.debug("HH poll done, no new negotiations to reply")
    else:
        logger.info("HH poll done, replied to {} new negotiations", new_count)
