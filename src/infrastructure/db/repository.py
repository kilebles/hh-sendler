import asyncpg

from src.domain.models import UserSession, UserTopic
from src.infrastructure.db.connection import get_pool


class UserSessionRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    # --- user_sessions ---

    async def get(self, user_id: int) -> UserSession | None:
        row = await self._pool.fetchrow(
            "SELECT user_id, created_at FROM user_sessions WHERE user_id=$1",
            user_id,
        )
        return UserSession(**dict(row)) if row else None

    async def create(self, user_id: int) -> UserSession:
        row = await self._pool.fetchrow(
            "INSERT INTO user_sessions (user_id) VALUES ($1) "
            "ON CONFLICT DO NOTHING "
            "RETURNING user_id, created_at",
            user_id,
        )
        if row is None:
            return await self.get(user_id)
        return UserSession(**dict(row))

    # --- user_topics ---

    async def get_topics(self, user_id: int) -> list[UserTopic]:
        rows = await self._pool.fetch(
            "SELECT user_id, vacancy, group_id, topic_id, submitted, created_at "
            "FROM user_topics WHERE user_id=$1",
            user_id,
        )
        return [UserTopic(**dict(r)) for r in rows]

    async def get_topic(self, user_id: int, vacancy: str) -> UserTopic | None:
        row = await self._pool.fetchrow(
            "SELECT user_id, vacancy, group_id, topic_id, submitted, created_at "
            "FROM user_topics WHERE user_id=$1 AND vacancy=$2",
            user_id, vacancy,
        )
        return UserTopic(**dict(row)) if row else None

    async def get_topic_by_group(self, group_id: int, topic_id: int) -> UserTopic | None:
        row = await self._pool.fetchrow(
            "SELECT user_id, vacancy, group_id, topic_id, submitted, created_at "
            "FROM user_topics WHERE group_id=$1 AND topic_id=$2",
            group_id, topic_id,
        )
        return UserTopic(**dict(row)) if row else None

    async def create_topic(
        self, user_id: int, vacancy: str, group_id: int, topic_id: int
    ) -> None:
        await self._pool.execute(
            "INSERT INTO user_topics (user_id, vacancy, group_id, topic_id) "
            "VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING",
            user_id, vacancy, group_id, topic_id,
        )

    async def update_topic_after_submission(
        self, user_id: int, vacancy: str, new_group_id: int, new_topic_id: int
    ) -> None:
        await self._pool.execute(
            "UPDATE user_topics SET submitted=TRUE, group_id=$3, topic_id=$4 "
            "WHERE user_id=$1 AND vacancy=$2",
            user_id, vacancy, new_group_id, new_topic_id,
        )

    # --- topic_messages ---

    async def save_topic_message(
        self, user_id: int, vacancy: str, message_id: int
    ) -> None:
        await self._pool.execute(
            "INSERT INTO topic_messages (user_id, vacancy, message_id) VALUES ($1, $2, $3)",
            user_id, vacancy, message_id,
        )

    async def get_topic_messages(self, user_id: int, vacancy: str) -> list[int]:
        rows = await self._pool.fetch(
            "SELECT message_id FROM topic_messages "
            "WHERE user_id=$1 AND vacancy=$2 ORDER BY id",
            user_id, vacancy,
        )
        return [r["message_id"] for r in rows]

    async def delete_topic_messages(self, user_id: int, vacancy: str) -> None:
        await self._pool.execute(
            "DELETE FROM topic_messages WHERE user_id=$1 AND vacancy=$2",
            user_id, vacancy,
        )

    # --- submission_counters ---

    async def next_submission_number(self, group_id: int) -> int:
        """Атомарно инкрементирует счётчик для группы и возвращает новый номер."""
        row = await self._pool.fetchrow(
            """
            INSERT INTO submission_counters (group_id, counter) VALUES ($1, 1)
            ON CONFLICT (group_id) DO UPDATE
                SET counter = submission_counters.counter + 1
            RETURNING counter
            """,
            group_id,
        )
        return row["counter"]


class HHReplyRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def is_replied(self, negotiation_id: str) -> bool:
        row = await self._pool.fetchrow(
            "SELECT 1 FROM hh_replied WHERE negotiation_id=$1", negotiation_id
        )
        return row is not None

    async def claim(self, negotiation_id: str) -> bool:
        """Атомарно резервирует negotiation_id перед отправкой.

        Возвращает True, если запись только что создана (можно отправлять),
        и False, если уже была отправлена/зарезервирована ранее.
        """
        row = await self._pool.fetchrow(
            "INSERT INTO hh_replied (negotiation_id) VALUES ($1) "
            "ON CONFLICT DO NOTHING RETURNING negotiation_id",
            negotiation_id,
        )
        return row is not None

    async def unclaim(self, negotiation_id: str) -> None:
        """Откатывает claim, если отправка сообщения не удалась."""
        await self._pool.execute(
            "DELETE FROM hh_replied WHERE negotiation_id=$1", negotiation_id
        )
