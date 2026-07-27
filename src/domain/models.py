from dataclasses import dataclass
from datetime import datetime


@dataclass
class UserSession:
    user_id: int
    created_at: datetime | None = None


@dataclass
class UserTopic:
    user_id: int
    vacancy: str        # "АНИМАТОР" | "МОНТАЖЕР"
    group_id: int
    topic_id: int
    submitted: bool = False
    created_at: datetime | None = None


@dataclass
class Negotiation:
    id: str
    state: str


@dataclass
class HhMessage:
    author_type: str
    text: str
    created_at: datetime
