from aiogram import Bot, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from loguru import logger

from src.application.submission_service import handle_submission, is_submission
from src.config.settings import settings
from src.infrastructure.db.repository import UserSessionRepository

router = Router(name="user")

_VACANCIES: dict[str, int] = {
    "АНИМАТОР": settings.animator_group_id,
    "МОНТАЖЕР": settings.montazher_group_id,
}

_TZ_TEXTS: dict[str, str] = {
    "АНИМАТОР": settings.tg_reply_text_animator,
    "МОНТАЖЕР": settings.tg_reply_text_montazher,
}

_SELECT_TEXT = (
    "Выберите вакансию, на которую откликались, и нажмите «Отправить».\n\n"
    "Вы можете выбрать обе вакансии и получить ТЗ по обеим.\n"
    "Повторный клик снимет выбор с вакансии."
)

_SUBMISSION_SELECT_TEXT = "Подскажите, для какой вакансии это тестовое задание?"


class VacancySelection(StatesGroup):
    selecting = State()
    submission_selecting = State()


def _build_keyboard(selected: set[str], submit_callback: str = "submit_vacancies") -> InlineKeyboardMarkup:
    def label(v: str) -> str:
        return f"✅ {v}" if v in selected else v

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=label("МОНТАЖЕР"), callback_data="toggle:МОНТАЖЕР"),
            InlineKeyboardButton(text=label("АНИМАТОР"), callback_data="toggle:АНИМАТОР"),
        ],
        [
            InlineKeyboardButton(text="Отправить", callback_data=submit_callback),
        ],
    ])


def _topic_name_from_id(user_id: int, username: str | None) -> str:
    return f"@{username}" if username else str(user_id)


@router.message(CommandStart(), F.chat.type == "private")
async def cmd_start(message: Message, state: FSMContext, repo: UserSessionRepository) -> None:
    user_id = message.from_user.id
    logger.info("User={} sent /start", user_id)
    await repo.create(user_id)
    await state.set_state(VacancySelection.selecting)
    await state.update_data(selected=[])
    await message.answer(_SELECT_TEXT, reply_markup=_build_keyboard(set()))


@router.callback_query(VacancySelection.selecting, F.data.startswith("toggle:"))
async def toggle_vacancy(callback: CallbackQuery, state: FSMContext) -> None:
    vacancy = callback.data.split(":")[1]
    data = await state.get_data()
    selected: set[str] = set(data.get("selected", []))
    if vacancy in selected:
        selected.discard(vacancy)
    else:
        selected.add(vacancy)
    await state.update_data(selected=list(selected))
    await callback.message.edit_reply_markup(reply_markup=_build_keyboard(selected))
    await callback.answer()


@router.callback_query(VacancySelection.selecting, F.data == "submit_vacancies")
async def submit_vacancies(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    repo: UserSessionRepository,
) -> None:
    data = await state.get_data()
    selected: list[str] = data.get("selected", [])

    if not selected:
        await callback.answer("Выберите хотя бы одну вакансию", show_alert=True)
        return

    user_id = callback.from_user.id
    username = callback.from_user.username
    topic_name = _topic_name_from_id(user_id, username)

    await callback.message.edit_reply_markup(reply_markup=None)
    await state.clear()

    for vacancy in selected:
        group_id = _VACANCIES[vacancy]
        logger.info("Creating topic | user={} vacancy={} group={}", user_id, vacancy, group_id)

        try:
            forum_topic = await bot.create_forum_topic(chat_id=group_id, name=topic_name)
        except Exception:
            logger.exception("Failed to create topic | user={} vacancy={}", user_id, vacancy)
            await callback.message.answer(f"Ошибка при создании топика для {vacancy}. Попробуйте позже.")
            continue

        topic_id = forum_topic.message_thread_id
        await repo.create_topic(user_id, vacancy, group_id, topic_id)
        logger.success("Topic created | user={} vacancy={} topic_id={}", user_id, vacancy, topic_id)

        await callback.message.answer(_TZ_TEXTS[vacancy])
        logger.info("TZ sent | user={} vacancy={}", user_id, vacancy)

        try:
            topic_msg = await bot.send_message(
                chat_id=group_id,
                message_thread_id=topic_id,
                text=_TZ_TEXTS[vacancy],
            )
            await repo.save_topic_message(user_id, vacancy, topic_msg.message_id)
        except Exception:
            logger.exception("Failed to mirror TZ into topic | user={} vacancy={}", user_id, vacancy)

    await callback.answer()


@router.callback_query(VacancySelection.submission_selecting, F.data.startswith("toggle:"))
async def toggle_submission_vacancy(callback: CallbackQuery, state: FSMContext) -> None:
    vacancy = callback.data.split(":")[1]
    data = await state.get_data()
    selected: set[str] = set(data.get("selected", []))
    if vacancy in selected:
        selected.discard(vacancy)
    else:
        selected.add(vacancy)
    await state.update_data(selected=list(selected))
    await callback.message.edit_reply_markup(reply_markup=_build_keyboard(selected, submit_callback="submit_submission"))
    await callback.answer()


@router.callback_query(VacancySelection.submission_selecting, F.data == "submit_submission")
async def submit_submission(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
    repo: UserSessionRepository,
) -> None:
    data = await state.get_data()
    selected: list[str] = data.get("selected", [])

    if not selected:
        await callback.answer("Выберите хотя бы одну вакансию", show_alert=True)
        return

    user_id = callback.from_user.id
    username = callback.from_user.username
    trigger_chat_id: int = data["trigger_chat_id"]
    trigger_message_id: int = data["trigger_message_id"]
    topic_name = _topic_name_from_id(user_id, username)

    await callback.message.edit_reply_markup(reply_markup=None)
    await state.clear()

    all_topics = await repo.get_topics(user_id)
    topics_by_vacancy = {t.vacancy: t for t in all_topics}

    for vacancy in selected:
        topic = topics_by_vacancy.get(vacancy)
        if topic is None or topic.submitted:
            logger.warning("No active topic for submission | user={} vacancy={}", user_id, vacancy)
            continue

        logger.info("Processing submission | user={} vacancy={}", user_id, vacancy)
        await handle_submission(
            bot=bot,
            repo=repo,
            topic=topic,
            trigger_chat_id=trigger_chat_id,
            trigger_message_id=trigger_message_id,
            topic_name=topic_name,
        )

    await callback.answer()


@router.message(F.chat.type == "private")
async def handle_private(message: Message, bot: Bot, repo: UserSessionRepository, state: FSMContext) -> None:
    user_id = message.from_user.id
    username = message.from_user.username
    content_type = message.content_type

    logger.debug("Private message | user={} type={}", user_id, content_type)

    session = await repo.get(user_id)
    if session is None:
        await repo.create(user_id)
        logger.info("New user={} created via message (no /start)", user_id)

    topics = await repo.get_topics(user_id)

    if not topics:
        await message.answer(_SELECT_TEXT, reply_markup=_build_keyboard(set()))
        return

    topic_name = _topic_name_from_id(user_id, username)
    active_topics = [t for t in topics if not t.submitted]

    if is_submission(message) and active_topics:
        if len(active_topics) == 1:
            logger.info("Submission detected | user={} vacancy={} type={}", user_id, active_topics[0].vacancy, content_type)
            await handle_submission(
                bot=bot,
                repo=repo,
                topic=active_topics[0],
                trigger_chat_id=message.chat.id,
                trigger_message_id=message.message_id,
                topic_name=topic_name,
            )
        else:
            logger.info("Submission detected, asking vacancy | user={} type={}", user_id, content_type)
            await state.set_state(VacancySelection.submission_selecting)
            await state.update_data(
                selected=[],
                trigger_chat_id=message.chat.id,
                trigger_message_id=message.message_id,
            )
            await message.answer(
                _SUBMISSION_SELECT_TEXT,
                reply_markup=_build_keyboard(set(), submit_callback="submit_submission"),
            )
        return

    for topic in topics:
        logger.debug("Forwarding | user={} vacancy={} → topic={}", user_id, topic.vacancy, topic.topic_id)
        try:
            result = await bot.copy_message(
                chat_id=topic.group_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
                message_thread_id=topic.topic_id,
            )
            if not topic.submitted:
                await repo.save_topic_message(user_id, topic.vacancy, result.message_id)
            logger.info("Forwarded | user={} vacancy={} → topic={}", user_id, topic.vacancy, topic.topic_id)
        except Exception:
            logger.exception("Failed to forward | user={} vacancy={} topic={}", user_id, topic.vacancy, topic.topic_id)
