from datetime import datetime

from pydantic import BaseModel


class HhVacancyDto(BaseModel):
    id: str
    name: str


class HhActiveVacanciesResponse(BaseModel):
    items: list[HhVacancyDto]


class HhNegotiationDto(BaseModel):
    id: str
    state: dict        # {"id": "response", ...}


class HhNegotiationsResponse(BaseModel):
    items: list[HhNegotiationDto]


class HhMessageDto(BaseModel):
    author: dict  # {"participant_type": "applicant" | "employer"}
    text: str
    created_at: datetime


class HhMessagesResponse(BaseModel):
    items: list[HhMessageDto]
