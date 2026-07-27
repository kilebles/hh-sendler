from src.infrastructure.db.connection import get_pool

_SQL = """
CREATE TABLE IF NOT EXISTS user_sessions (
    user_id    BIGINT PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_topics (
    user_id    BIGINT NOT NULL,
    vacancy    TEXT NOT NULL,
    group_id   BIGINT NOT NULL,
    topic_id   BIGINT NOT NULL,
    submitted  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, vacancy)
);

CREATE INDEX IF NOT EXISTS idx_user_topics_group_topic
    ON user_topics (group_id, topic_id);

CREATE TABLE IF NOT EXISTS hh_replied (
    negotiation_id TEXT PRIMARY KEY,
    replied_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS submission_counters (
    group_id   BIGINT PRIMARY KEY,
    counter    INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS topic_messages (
    id         SERIAL PRIMARY KEY,
    user_id    BIGINT NOT NULL,
    vacancy    TEXT NOT NULL,
    message_id BIGINT NOT NULL,
    sent_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_topic_messages_user_vacancy
    ON topic_messages (user_id, vacancy);
"""


async def run_migrations() -> None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(_SQL)
