from datetime import timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload
from starlette.status import HTTP_303_SEE_OTHER

from app.database import get_db
from app.dependencies import current_user
from app.limiter import limiter
from app.models import AuditEvent, Subscription, User, VerificationRequest, utcnow
from app.security import csrf_token, valid_csrf
from app.subscriptions import PROVIDERS

router = APIRouter()


def templates(request: Request):
    return request.app.state.templates


@router.get("/dashboard")
def dashboard(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        return RedirectResponse("/admin", status_code=HTTP_303_SEE_OTHER)
    subscriptions = [item for item in user.subscriptions if item.status == "Activa"]
    active_providers = {item.provider for item in subscriptions}
    providers = {name: key for name, key in PROVIDERS.items() if name in active_providers}
    requests = db.scalars(
        select(VerificationRequest)
        .options(joinedload(VerificationRequest.subscription))
        .where(VerificationRequest.customer_id == user.id)
        .order_by(VerificationRequest.created_at.desc())
    ).all()
    return templates(request).TemplateResponse(
        request=request,
        name="dashboard.html",
        context={"user": user, "providers": providers, "subscriptions": subscriptions, "requests": requests,
                 "csrf_token": csrf_token(request), "error": request.query_params.get("error")},
    )


@router.post("/requests")
@limiter.limit("5/minute")
def create_request(
    request: Request,
    summary: str = Form(..., min_length=5, max_length=240),
    sensitive: bool = Form(False),
    subscription_id: int | None = Form(None),
    csrf: str = Form(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role != "customer":
        return RedirectResponse("/admin", status_code=HTTP_303_SEE_OTHER)
    if not valid_csrf(request, csrf):
        return RedirectResponse("/dashboard?error=La+sesion+del+formulario+vencio", status_code=HTTP_303_SEE_OTHER)

    # Scope the lookup to this customer even if a different ID is posted.
    owned = db.scalars(select(Subscription).where(Subscription.customer_id == user.id)).all()
    active = [item for item in owned if item.status == "Activa"]
    if len(owned) == 1:
        subscription = owned[0]
    elif subscription_id is None and len(active) == 1:
        subscription = active[0]
    else:
        subscription = next((item for item in active if item.id == subscription_id), None)
    if subscription is None or subscription.status != "Activa":
        return RedirectResponse("/dashboard?error=Selecciona+una+suscripcion+activa", status_code=HTTP_303_SEE_OTHER)

    since = utcnow() - timedelta(minutes=1)
    recent_count = db.scalar(
        select(func.count(VerificationRequest.id)).where(
            VerificationRequest.customer_id == user.id,
            VerificationRequest.created_at >= since,
        )
    ) or 0
    if recent_count >= 3:
        return RedirectResponse("/dashboard?error=Limite+de+solicitudes+alcanzado", status_code=HTTP_303_SEE_OTHER)

    open_request = db.scalar(
        select(VerificationRequest.id).where(
            VerificationRequest.customer_id == user.id,
            VerificationRequest.status.in_(["pending", "admin_review"]),
        ).limit(1)
    )
    if open_request:
        return RedirectResponse("/dashboard?error=Ya+tienes+una+solicitud+en+curso", status_code=HTTP_303_SEE_OTHER)

    status = "admin_review" if sensitive else "pending"
    verification = VerificationRequest(
        customer_id=user.id,
        subscription_id=subscription.id,
        status=status,
        summary=summary.strip(),
    )
    db.add(verification)
    db.flush()
    db.add(AuditEvent(actor_id=user.id, action="request_created", entity_type="verification_request", entity_id=verification.id))
    db.commit()
    return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
