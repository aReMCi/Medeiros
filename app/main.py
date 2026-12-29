from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.database import engine, get_db
from app.limiter import limiter
from app.models import User
from app.predeploy import prepare_database
from app.routes import admin, auth, portal


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # A Railway service can also be started directly, without its pre-deploy step.
    if settings.railway_project_id:
        await run_in_threadpool(prepare_database, engine)
    yield


app = FastAPI(
    title=settings.app_name,
    docs_url=None if settings.environment == "production" else "/docs",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="portal_session",
    max_age=60 * 60 * 8,
    same_site="lax",
    https_only=settings.cookie_secure,
)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="app/templates")
app.state.templates = templates

app.include_router(auth.router)
app.include_router(portal.router)
app.include_router(admin.router)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse("static/image/logo-fondo-blanco.jpeg", media_type="image/jpeg")


@app.get("/health", response_class=HTMLResponse, include_in_schema=False)
def health(db: Session = Depends(get_db)) -> HTMLResponse:
    try:
        db.execute(select(User.id).limit(1))
    except SQLAlchemyError:
        return HTMLResponse("unavailable", status_code=503)
    return HTMLResponse("ok")


@app.get("/", include_in_schema=False)
def home(request: Request):
    if request.session.get("user_id"):
        from fastapi.responses import RedirectResponse

        return RedirectResponse("/dashboard", status_code=303)
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/login", status_code=303)
