import asyncio
import re
from pathlib import Path

import httpx
from loguru import logger

from src.config.settings import settings
from src.infrastructure.hh.dto import (
    HhActiveVacanciesResponse,
    HhMessagesResponse,
    HhNegotiationsResponse,
)

_BASE = "https://api.hh.ru"
_USER_AGENT = "hh-searcher/1.0 (yeelisey@gmail.com)"
_ENV_PATH = Path(__file__).parent.parent.parent.parent / ".env"
_MAX_RETRIES = 3
_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


async def _send_with_retry(send) -> httpx.Response:
    for attempt in range(_MAX_RETRIES + 1):
        try:
            resp = await send()
        except httpx.TransportError as exc:
            if attempt == _MAX_RETRIES:
                raise
            delay = 2**attempt
            logger.warning("HH request transport error ({}), retrying in {}s", exc, delay)
            await asyncio.sleep(delay)
            continue

        if resp.status_code in _RETRYABLE_STATUSES and attempt < _MAX_RETRIES:
            delay = 2**attempt
            logger.warning(
                "HH request got status {}, retrying in {}s", resp.status_code, delay
            )
            await asyncio.sleep(delay)
            continue

        return resp
    raise AssertionError("unreachable")


def _persist_tokens(access_token: str, refresh_token: str) -> None:
    text = _ENV_PATH.read_text(encoding="utf-8")
    text = re.sub(r"^HH_ACCESS_TOKEN=.*$", f"HH_ACCESS_TOKEN={access_token}", text, flags=re.MULTILINE)
    text = re.sub(r"^HH_REFRESH_TOKEN=.*$", f"HH_REFRESH_TOKEN={refresh_token}", text, flags=re.MULTILINE)
    _ENV_PATH.write_text(text, encoding="utf-8")


class HHClient:
    def __init__(self) -> None:
        self._access_token = settings.hh_access_token
        self._refresh_token = settings.hh_refresh_token
        self._http = httpx.AsyncClient(base_url=_BASE, timeout=30)

    def _auth_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._access_token}",
            "HH-User-Agent": _USER_AGENT,
        }

    async def _refresh_token_pair(self) -> None:
        logger.info("HH access token expired, refreshing...")
        resp = await self._http.post(
            "https://api.hh.ru/token",
            headers={"HH-User-Agent": _USER_AGENT},
            data={
                "grant_type": "refresh_token",
                "refresh_token": self._refresh_token,
                "client_id": settings.hh_client_id,
                "client_secret": settings.hh_client_secret,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        self._access_token = data["access_token"]
        self._refresh_token = data["refresh_token"]
        _persist_tokens(self._access_token, self._refresh_token)
        logger.success("HH token refreshed successfully")

    async def _get(self, url: str, **kwargs) -> dict:
        logger.debug("HH GET {}", url)
        resp = await _send_with_retry(
            lambda: self._http.get(url, headers=self._auth_headers(), **kwargs)
        )
        if resp.status_code == 401:
            await self._refresh_token_pair()
            resp = await _send_with_retry(
                lambda: self._http.get(url, headers=self._auth_headers(), **kwargs)
            )
        resp.raise_for_status()
        return resp.json()

    async def _post(self, url: str, **kwargs) -> None:
        logger.debug("HH POST {}", url)
        resp = await _send_with_retry(
            lambda: self._http.post(url, headers=self._auth_headers(), **kwargs)
        )
        if resp.status_code == 401:
            await self._refresh_token_pair()
            resp = await _send_with_retry(
                lambda: self._http.post(url, headers=self._auth_headers(), **kwargs)
            )
        resp.raise_for_status()

    async def get_active_vacancies(self) -> HhActiveVacanciesResponse:
        data = await self._get(f"/employers/{settings.hh_employer_id}/vacancies/active")
        return HhActiveVacanciesResponse.model_validate(data)

    async def get_negotiations(self, vacancy_id: str) -> HhNegotiationsResponse:
        data = await self._get(
            "/negotiations/response", params={"vacancy_id": vacancy_id, "per_page": 50}
        )
        result = HhNegotiationsResponse.model_validate(data)
        logger.debug(
            "HH negotiations fetched | vacancy_id={} count={}", vacancy_id, len(result.items)
        )
        return result

    async def get_messages(self, negotiation_id: str) -> HhMessagesResponse:
        data = await self._get(f"/negotiations/{negotiation_id}/messages")
        return HhMessagesResponse.model_validate(data)

    async def send_message(self, negotiation_id: str, text: str) -> None:
        await self._post(
            f"/negotiations/{negotiation_id}/messages",
            data={"message": text},
        )
        logger.success("HH reply sent → negotiation_id={}", negotiation_id)

    async def aclose(self) -> None:
        await self._http.aclose()
