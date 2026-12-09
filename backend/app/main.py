from fastapi import FastAPI, Response
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.activity_export_routes import router as activity_export_router
from app.activity_routes import router as activity_router
from app.auth import router as auth_router
from app.case_routes import router as case_router
from app.dashboard_routes import router as dashboard_router
from app.db import get_session
from app.duplicate_routes import router as duplicate_router
from app.notification_routes import router as notification_router
from app.product_routes import router as product_router
from app.search_run_routes import router as search_run_router
from app.settings_routes import router as settings_router
from app.source_routes import router as source_router
from app.support_routes import router as support_router

app = FastAPI(title="Literature Monitoring API")
app.include_router(support_router)
app.include_router(auth_router)
app.include_router(activity_router)
app.include_router(activity_export_router)
app.include_router(search_run_router)
app.include_router(source_router)
app.include_router(product_router)
app.include_router(settings_router)
app.include_router(case_router)
app.include_router(dashboard_router)
app.include_router(duplicate_router)
app.include_router(notification_router)


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    try:
        with get_session() as session:
            session.execute(text("SELECT 1"))
    except (SQLAlchemyError, ValidationError):
        response.status_code = 503
        return {"status": "unavailable"}
    return {"status": "ok"}
