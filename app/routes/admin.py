from datetime import date
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import ScalarResult, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.exc import StaleDataError
from starlette.status import HTTP_303_SEE_OTHER

from app.database import get_db
from app.dependencies import admin_user
from app.models import AuditEvent, Subscription, User, VerificationRequest
from app.phone import normalize_phone
from app.pins import generate_pin
from app.security import csrf_token, valid_csrf
from app.subscriptions import FLUJO, PROVIDERS, service_account, subscription_period

router = APIRouter(prefix="/admin")


def templates(request: Request):
    return request.app.state.templates


def audit(db: Session, actor: User, action: str, entity: str, entity_id: int | None) -> None:
    db.add(AuditEvent(actor_id=actor.id, action=action, entity_type=entity, entity_id=entity_id))


def admin_error(message: str, *, historical: bool = False) -> RedirectResponse:
    page = "/admin/historico" if historical else "/admin"
    return RedirectResponse(page + "?" + urlencode({"error": message}), status_code=HTTP_303_SEE_OTHER)


def issue_pin(request: Request, db: Session, admin: User, client: User) -> Response:
    action = "pin_reset" if client.pin else "pin_issued"
    issued_pin = generate_pin(client)
    audit(db, admin, action, "user", client.id)
    try:
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        return admin_error("El acceso del cliente cambió. Actualiza el directorio antes de volver a intentarlo.")
    # Render only this POST response. Never put a PIN in a redirect, flash cookie or audit record.
    return templates(request).TemplateResponse(
        request=request, name="pin_issued.html",
        context={"user": admin, "client": client, "issued_pin": issued_pin, "csrf_token": csrf_token(request)},
        headers={"Cache-Control": "no-store, private", "Referrer-Policy": "no-referrer"},
    )


def revoke_customer_sessions(client: User) -> None:
    if client.pin:
        client.pin.version += 1


def save_client(request: Request, db: Session, admin: User, client: User, phone: str, full_name: str) -> Response:
    number = normalize_phone(phone)
    if not number:
        return admin_error("Ingresa un número de celular de 7 a 15 dígitos.")
    if len(full_name.strip()) < 2:
        return admin_error("Ingresa el nombre completo del cliente.")
    creating = client.id is None
    if not creating and client.phone != number:
        revoke_customer_sessions(client)
    client.phone = number
    client.full_name = full_name.strip()
    db.add(client)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(User.id).where(User.phone == number)) is not None:
            return admin_error("Ese número de celular ya está registrado.")
        raise
    audit(db, admin, "client_created" if creating else "client_updated", "user", client.id)
    if creating:
        return issue_pin(request, db, admin, client)
    db.commit()
    return RedirectResponse("/admin", status_code=HTTP_303_SEE_OTHER)


def subscription_records(db: Session) -> ScalarResult[Subscription]:
    return db.scalars(
        select(Subscription).options(joinedload(Subscription.customer)).order_by(Subscription.id.desc())
    )


@router.get("/historico")
def history(request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    clients = db.scalars(select(User).where(User.role == "customer").order_by(User.full_name)).all()
    subscriptions = [sub for sub in subscription_records(db) if sub.is_archived]
    return templates(request).TemplateResponse(
        request=request,
        name="historico.html",
        context={"user": admin, "clients": clients, "subscriptions": subscriptions,
                 "providers": PROVIDERS, "historical": True, "csrf_token": csrf_token(request),
                 "error": request.query_params.get("error")},
    )


@router.get("")
def dashboard(request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    clients = db.scalars(
        select(User).options(joinedload(User.pin)).where(User.role == "customer").order_by(User.full_name)
    ).all()
    subscriptions = []
    saved_emails: dict[str, dict[str, str]] = {provider: {} for provider in PROVIDERS if provider != FLUJO}
    for sub in subscription_records(db):
        # Keep the most recent spelling, including accounts from the archive.
        email = (sub.account_email or "").strip()
        if email and sub.provider in saved_emails:
            saved_emails[sub.provider].setdefault(email.casefold(), email)
        if not sub.is_archived:
            subscriptions.append(sub)
    by_client: dict[int, list[Subscription]] = {}
    for sub in reversed(subscriptions):
        if sub.customer_id is not None:
            by_client.setdefault(sub.customer_id, []).append(sub)
    requests = db.scalars(
        select(VerificationRequest)
        .options(joinedload(VerificationRequest.customer), joinedload(VerificationRequest.subscription))
        .order_by(VerificationRequest.created_at.desc())
        .limit(100)
    ).all()
    return templates(request).TemplateResponse(
        request=request,
        name="admin.html",
        context={"user": admin, "clients": clients, "subscriptions": subscriptions,
                 "providers": PROVIDERS, "today": date.today().isoformat(), "historical": False,
                 "subscriptions_by_client": by_client, "saved_emails": saved_emails,
                 "requests": requests, "csrf_token": csrf_token(request),
                 "error": request.query_params.get("error")},
    )


@router.post("/clients")
def create_client(
    request: Request,
    phone: str = Form(..., max_length=32),
    full_name: str = Form(..., min_length=2, max_length=160),
    csrf: str = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin?error=Formulario+invalido", status_code=HTTP_303_SEE_OTHER)
    client = User(role="customer")
    return save_client(request, db, admin, client, phone, full_name)


def customer_for_update(db: Session, client_id: int) -> User | None:
    return db.scalar(
        select(User).options(joinedload(User.pin))
        .where(User.id == client_id, User.role == "customer").with_for_update()
    )


@router.post("/clients/{client_id}/pin")
def reset_pin(
    client_id: int,
    request: Request,
    csrf: str = Form(""),
    version: int = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return admin_error("Formulario inválido.")
    client = customer_for_update(db, client_id)
    if not client or not client.is_active or not client.phone:
        return admin_error("Se requiere un cliente activo con celular registrado.")
    if version != (client.pin.version if client.pin else 0):
        return admin_error("El PIN ya cambió. Revisa el estado del cliente en el directorio.")
    return issue_pin(request, db, admin, client)


@router.post("/clients/{client_id}/edit")
def edit_client(
    client_id: int,
    request: Request,
    phone: str = Form(..., max_length=32),
    full_name: str = Form(..., min_length=2, max_length=160),
    csrf: str = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin?error=Formulario+invalido", status_code=HTTP_303_SEE_OTHER)
    client = customer_for_update(db, client_id)
    if client is None:
        return admin_error("Cliente no encontrado.")
    return save_client(request, db, admin, client, phone, full_name)


@router.post("/clients/{client_id}/toggle")
def toggle_client(
    client_id: int,
    request: Request,
    csrf: str = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin?error=Formulario+invalido", status_code=HTTP_303_SEE_OTHER)
    client = customer_for_update(db, client_id)
    if client is None:
        return RedirectResponse("/admin?error=Cliente+no+encontrado", status_code=HTTP_303_SEE_OTHER)
    client.is_active = not client.is_active
    if not client.is_active:
        revoke_customer_sessions(client)
    audit(db, admin, "client_activated" if client.is_active else "client_deactivated", "user", client.id)
    db.commit()
    return RedirectResponse("/admin", status_code=HTTP_303_SEE_OTHER)


def validate_customer(db: Session, customer_id: int | None, current_id: int | None = None) -> None:
    if customer_id is None:
        return
    customer = db.get(User, customer_id)
    if not customer or customer.role != "customer" or (not customer.is_active and customer_id != current_id):
        raise ValueError("Elige un cliente activo o deja la cuenta sin asignar.")


async def submitted_accounts(request: Request) -> dict[str, str]:
    form = await request.form()
    return {
        name: str(form.get("username_flujo" if name == FLUJO else f"email_{key}", ""))
        for name, key in PROVIDERS.items()
    }


def validate_emails(db: Session, customer_id: int | None, emails: dict[str, str], editing: int | None = None) -> None:
    owners = {}
    if customer_id is not None:
        registered = db.execute(
            select(Subscription.id, Subscription.provider, Subscription.account_email)
            .where(Subscription.customer_id == customer_id, Subscription.provider != FLUJO,
                   Subscription.account_email.is_not(None))
        )
        for sub_id, provider, email in registered:
            if sub_id != editing:
                owners[email.casefold()] = provider
    for provider, address in emails.items():
        existing = owners.setdefault(address.casefold(), provider)
        if existing != provider:
            raise ValueError(f"Usa un correo diferente para {provider} y {existing}.")


def subscription_redirect(provider: str, *, historical: bool = False) -> RedirectResponse:
    page = "/admin/historico" if historical else "/admin"
    return RedirectResponse(f"{page}#servicio-{PROVIDERS[provider]}", status_code=HTTP_303_SEE_OTHER)


@router.post("/subscriptions")
def create_subscription(
    request: Request,
    providers: list[str] = Form(default_factory=list),
    form_accounts: dict[str, str] = Depends(submitted_accounts),
    customer_id: int | None = Form(None),
    start_date: str = Form("", max_length=10),
    months_paid: str = Form("", max_length=8),
    csrf: str = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return admin_error("Formulario inválido.")
    if not providers or any(provider not in PROVIDERS for provider in providers):
        return admin_error("Selecciona al menos una cuenta de la lista.")
    try:
        validate_customer(db, customer_id)
        accounts = {name: service_account(name, form_accounts[name]) for name in dict.fromkeys(providers)}
        validate_emails(db, customer_id, {name: value for name, value in accounts.items() if name != FLUJO})
        start, months, expiry = subscription_period(start_date, months_paid)
    except ValueError as error:
        return admin_error(str(error))

    # A single purchase can include several independently editable subscriptions.
    for provider, account in accounts.items():
        subscription = Subscription(
            customer_id=customer_id,
            provider=provider,
            account_label=provider,
            account_email=account if provider != FLUJO else None,
            account_username=account if provider == FLUJO else None,
            start_date=start,
            months_paid=months,
            expires_at=expiry,
        )
        db.add(subscription)
        db.flush()
        audit(db, admin, "subscription_created", "subscription", subscription.id)
    db.commit()
    return subscription_redirect(providers[0], historical=expiry.date() <= date.today())


@router.post("/subscriptions/{subscription_id}/edit")
def edit_subscription(
    subscription_id: int,
    request: Request,
    provider: str = Form(""),
    account_email: str = Form(""),
    account_username: str = Form(""),
    customer_id: int | None = Form(None),
    start_date: str = Form("", max_length=10),
    months_paid: str = Form("", max_length=8),
    csrf: str = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return admin_error("Formulario inválido.")
    subscription = db.get(Subscription, subscription_id)
    if subscription is None:
        return admin_error("Suscripción o cuenta inválida.")
    if provider not in PROVIDERS:
        return admin_error("Suscripción o cuenta inválida.", historical=subscription.is_archived)
    try:
        validate_customer(db, customer_id, subscription.customer_id)
        account = service_account(provider, account_username if provider == FLUJO else account_email)
        if provider != FLUJO:
            validate_emails(db, customer_id, {provider: account}, editing=subscription.id)
        # Leave the original expiration intact when editing a legacy assignment without a billing period.
        if subscription.start_date is not None or start_date or months_paid:
            subscription.start_date, subscription.months_paid, subscription.expires_at = subscription_period(
                start_date, months_paid
            )
    except ValueError as error:
        return admin_error(str(error), historical=subscription.is_archived)
    subscription.customer_id = customer_id
    subscription.account_email = account if provider != FLUJO else None
    subscription.account_username = account if provider == FLUJO else None
    if subscription.provider != provider:
        subscription.provider = provider
        subscription.account_label = provider
    audit(db, admin, "subscription_updated", "subscription", subscription.id)
    db.commit()
    return subscription_redirect(subscription.provider, historical=subscription.is_archived)


@router.post("/subscriptions/{subscription_id}/toggle")
def toggle_subscription(
    subscription_id: int,
    request: Request,
    csrf: str = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin?error=Formulario+invalido", status_code=HTTP_303_SEE_OTHER)
    subscription = db.get(Subscription, subscription_id)
    if subscription is None:
        return RedirectResponse("/admin?error=Suscripcion+no+encontrada", status_code=HTTP_303_SEE_OTHER)
    subscription.is_active = not subscription.is_active
    audit(db, admin, "subscription_activated" if subscription.is_active else "subscription_deactivated", "subscription", subscription.id)
    db.commit()
    return subscription_redirect(subscription.provider, historical=subscription.is_active and subscription.is_archived)


@router.post("/requests/{request_id}/update")
def update_request(
    request_id: int,
    request: Request,
    status: str = Form(...),
    admin_note: str = Form("", max_length=1000),
    csrf: str = Form(...),
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    if not valid_csrf(request, csrf):
        return RedirectResponse("/admin?error=Formulario+invalido", status_code=HTTP_303_SEE_OTHER)
    allowed = {"pending", "admin_review", "completed", "closed"}
    verification = db.get(VerificationRequest, request_id)
    if verification is None or status not in allowed:
        return RedirectResponse("/admin?error=Solicitud+o+estado+invalido", status_code=HTTP_303_SEE_OTHER)
    verification.status = status
    verification.admin_note = admin_note.strip() or None
    audit(db, admin, "request_updated", "verification_request", verification.id)
    db.commit()
    return RedirectResponse("/admin", status_code=HTTP_303_SEE_OTHER)
