"""Settings > how often the scheduled search runs (plan 6.3)."""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.db import get_session
from app.models import AppSetting
from app.search_runs import DEFAULT_FREQUENCY_DAYS, FREQUENCY_KEY
from app.settings_common import SuperAdmin, record_change

# One year: longer would hide a source for more than the archive window of the prototype.
MAX_FREQUENCY_DAYS = 365


class SearchSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    search_frequency_days: int = Field(ge=1, le=MAX_FREQUENCY_DAYS, strict=True)


router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/search")
def read_search_settings(session: SuperAdmin) -> SearchSettings:
    with get_session() as db:
        setting = db.get(AppSetting, FREQUENCY_KEY)
        days = setting.value if setting else DEFAULT_FREQUENCY_DAYS
    return SearchSettings(search_frequency_days=days)


@router.put("/search")
def update_search_settings(body: SearchSettings, session: SuperAdmin) -> SearchSettings:
    # shortcut: two first-ever saves at the same moment make one fail; use an upsert if it matters.
    days = body.search_frequency_days
    with get_session() as db:
        setting = db.get(AppSetting, FREQUENCY_KEY, with_for_update=True)
        old = setting.value if setting else DEFAULT_FREQUENCY_DAYS
        if days != old:
            if setting:
                setting.value = days
            else:
                db.add(AppSetting(key=FREQUENCY_KEY, value=days))
            record_change(
                db,
                session.role,
                "settings.updated",
                FREQUENCY_KEY,
                {FREQUENCY_KEY: old},
                {FREQUENCY_KEY: days},
            )
            db.commit()
    return body
