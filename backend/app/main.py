from fastapi import FastAPI, Response
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.auth import router as auth_router
from app.db import get_session
from app.search_run_routes import router as search_run_router

app = FastAPI(title="Literature Monitoring API")
app.include_router(auth_router)
app.include_router(search_run_router)


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    try:
        with get_session() as session:
            session.execute(text("SELECT 1"))
    except (SQLAlchemyError, ValidationError):
        response.status_code = 503
        return {"status": "unavailable"}
    return {"status": "ok"}
