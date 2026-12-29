from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.status import HTTP_303_SEE_OTHER

from app.database import get_db
from app.limiter import limiter
from app.models import AuditEvent, User
from app.phone import normalize_phone
from app.security import csrf_token, valid_csrf, verify_password

router = APIRouter()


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
    email: str | None = Form(None, max_length=255),
    password: str | None = Form(None, max_length=256),
    csrf: str = Form(...),
    db: Session = Depends(get_db),
):
    admin = email is not None and phone is None
    if not valid_csrf(request, csrf):
        return login_form(request, admin, "La sesión del formulario venció. Intenta de nuevo.", 400)

    user = None
    if admin:
        user = db.scalar(select(User).where(User.role == "admin", User.email == email.strip().lower()))
        if not (user and user.is_active and password and user.password_hash
                and verify_password(password, user.password_hash)):
            return login_form(request, True, "Correo o contraseña incorrectos.", 401)
    elif email is None and (number := normalize_phone(phone or "")):
        user = db.scalar(select(User).where(User.role == "customer", User.phone == number, User.is_active.is_(True)))
    if user is None:
        return login_form(request, False, "No se pudo ingresar con ese número de celular.", 401)
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["csrf_token"] = csrf_token(request)
    db.add(AuditEvent(actor_id=user.id, action="login", entity_type="user", entity_id=user.id))
    db.commit()
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)


@router.post("/logout")
def logout(request: Request, csrf: str = Form(...)):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    request.session.clear()
    return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)
