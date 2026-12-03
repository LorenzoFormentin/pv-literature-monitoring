from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app.auth import SessionInfo, require_superadmin, require_user
from app.db import get_session
from app.models import SearchRun
from app.search_runs import RunAlreadyActive, create_run
from app.worker import enqueue


class RunInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trigger: str
    requested_by: str | None
    started_at: datetime
    finished_at: datetime | None
    outcome: str | None
    counts: dict[str, int] | None


router = APIRouter(prefix="/search-runs", tags=["search runs"])


@router.post("", status_code=202)
def start(session: Annotated[SessionInfo, Depends(require_superadmin)]) -> RunInfo:
    with get_session() as db:
        try:
            run = create_run(db, "manual", session.role)
        except RunAlreadyActive:
            raise HTTPException(409, "A search is already in progress") from None
        db.commit()
        info = RunInfo.model_validate(run)
    try:
        enqueue(info.id)
    except Exception:
        raise HTTPException(503, "The search could not be queued") from None
    return info


@router.get("/{run_id}", dependencies=[Depends(require_user)])
def read(run_id: int) -> RunInfo:
    with get_session() as db:
        run = db.get(SearchRun, run_id)
        if run is None:
            raise HTTPException(404, "Search run not found")
        return RunInfo.model_validate(run)
