from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_TEXTS_DIR = Path(__file__).parent.parent.parent / "texts"


def _read_text(filename: str) -> str:
    return (_TEXTS_DIR / filename).read_text(encoding="utf-8").strip()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Telegram
    bot_token: str
    animator_group_id: int
    montazher_group_id: int
    final_group_id_animator: int
    final_group_id_montazher: int

    # HH
    hh_client_id: str
    hh_client_secret: str
    hh_access_token: str
    hh_refresh_token: str
    hh_employer_id: str
    hh_poll_interval_seconds: int = 300

    # Submission auto-reply delay (randomized, seconds)
    submission_reply_delay_min_seconds: int = 180
    submission_reply_delay_max_seconds: int = 300

    # DB
    database_url: str

    # TG auto-reply texts (loaded from files)
    @property
    def tg_reply_text_animator(self) -> str:
        return _read_text("animator.txt")

    @property
    def tg_reply_text_montazher(self) -> str:
        return _read_text("montazher.txt")

    # HH auto-reply texts (loaded from files)
    @property
    def hh_auto_reply_text_animator(self) -> str:
        return _read_text("hh_animator.txt")

    @property
    def hh_auto_reply_text_montazher(self) -> str:
        return _read_text("hh_montazher.txt")


settings = Settings()
