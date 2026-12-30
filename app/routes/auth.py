import logging

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.exc import StaleDataError
from starlette.status import HTTP_303_SEE_OTHER

from app.database import get_db
from app.limiter import limiter
from app.models import AuditEvent, User
from app.phone import normalize_phone
from app.pins import LOCK_MINUTES, MAX_FAILURES, check_pin, set_pin, valid_pin
from app.security import csrf_token, valid_csrf, verify_password

router = APIRouter()
logger = logging.getLogger(__name__)
PIN_ERROR = (
    f"Revisa el celular y el PIN. Tras {MAX_FAILURES} intentos fallidos, espera {LOCK_MINUTES} minutos. "
    "Si olvidaste tu PIN, solicita uno nuevo al administrador."
)


def start_session(request: Request, user: User):
    request.session.clear()
    request.session["user_id"] = user.id
    if user.role == "customer":
        request.session["pin_version"] = user.pin.version
    csrf_token(request)
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


def login_form(request: Request, admin: bool, error: str | None = None, status: int = 200):
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"csrf_token": csrf_token(request), "admin_login": admin, "error": error},
        status_code=status,
    )


@router.get("/login")
def login_page(request: Request, admin: bool = False):
    if request.session.get("user_id"):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    return login_form(request, admin)


@router.post("/login")
@limiter.limit("10/minute")
def login(
    request: Request,
    phone: str | None = Form(None, max_length=32),
    pin: str = Form(""),
    email: str | None = Form(None, max_length=255),
    password: str | None = Form(None, max_length=256),
    csrf: str = Form(...),
    db: Session = Depends(get_db),
):
    admin = email is not None and phone is None
    if not valid_csrf(request, csrf):
        return login_form(request, admin, "La sesión del formulario venció. Intenta de nuevo.", 400)

    stage = "consultar_usuario"
    try:
        user = None
        if admin:
            user = db.scalar(select(User).where(User.role == "admin", User.email == email.strip().lower()))
            if not (user and user.is_active and password and user.password_hash
                    and verify_password(password, user.password_hash)):
                return login_form(request, True, "Correo o contraseña incorrectos.", 401)
        else:
            number = normalize_phone(phone or "")
            if email is None and number:
                user = db.scalar(
                    select(User).options(joinedload(User.pin))
                    .where(User.role == "customer", User.phone == number, User.is_active.is_(True))
                    .with_for_update()
                )
            if not check_pin(user.pin if user else None, pin):
                db.commit()
                return login_form(request, False, PIN_ERROR, 401)

        stage = "registrar_acceso"
        db.add(AuditEvent(actor_id=user.id, action="login", entity_type="user", entity_id=user.id))
        db.commit()
    except SQLAlchemyError as error:
        # PyMySQL puts its numeric error code first. Messages and SQL can contain customer data.
        args = getattr(getattr(error, "orig", None), "args", ())
        code = args[0] if args and isinstance(args[0], int) else "desconocido"
        logger.error("login_error etapa=%s tipo=%s codigo=%s", stage, type(error).__name__, code)
        db.rollback()
        return login_form(request, admin, "No se pudo completar el ingreso. Inténtalo de nuevo en unos minutos.", 503)

    return start_session(request, user)


def pin_owner(request: Request, db: Session, *, lock: bool = False) -> User | None:
    customer_id = request.session.get("user_id")
    if not customer_id:
        return None
    query = (
        select(User).options(joinedload(User.pin))
        .where(User.id == customer_id, User.role == "customer", User.is_active.is_(True))
    )
    user = db.scalar(query.with_for_update() if lock else query)
    if not user or not user.pin or not user.pin.is_permanent or user.pin.version != request.session.get("pin_version"):
        return None
    return user


def pin_form(request: Request, user: User | None, error: str | None = None, status: int = 200):
    if user is None:
        if request.session.get("user_id") and "pin_version" not in request.session:
            return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
        request.session.clear()
        return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)
    return request.app.state.templates.TemplateResponse(
        request=request, name="pin.html",
        context={"user": user, "csrf_token": csrf_token(request), "error": error},
        headers={"Cache-Control": "no-store"}, status_code=status,
    )


@router.get("/pin")
def pin_page(request: Request, db: Session = Depends(get_db)):
    return pin_form(request, pin_owner(request, db))


@router.post("/pin")
@limiter.limit("10/minute")
def change_pin(
    request: Request,
    csrf: str = Form(""),
    current_pin: str = Form(""),
    new_pin: str = Form(""),
    confirm_pin: str = Form(""),
    db: Session = Depends(get_db),
):
    user = pin_owner(request, db, lock=True)
    if not user:
        return pin_form(request, None)
    if not valid_csrf(request, csrf):
        return pin_form(request, user, "La sesión del formulario venció. Intenta de nuevo.", 400)
    if not valid_pin(new_pin) or new_pin != confirm_pin:
        return pin_form(request, user, "Escribe el mismo PIN de seis dígitos en ambos campos.", 400)
    if not check_pin(user.pin, current_pin):
        db.commit()
        return pin_form(request, user, PIN_ERROR, 401)
    if current_pin == new_pin:
        return pin_form(request, user, "Elige un PIN distinto del anterior.", 400)
    set_pin(user, new_pin)
    db.add(AuditEvent(actor_id=user.id, action="pin_changed", entity_type="user", entity_id=user.id))
    try:
        db.commit()
    except StaleDataError:
        db.rollback()
        return pin_form(request, None)
    return start_session(request, user)


@router.post("/logout")
def logout(request: Request, csrf: str = Form(...)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    request.session.clear()
    return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)
