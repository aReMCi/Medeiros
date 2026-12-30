import re
from datetime import date, datetime, timedelta

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.limiter import limiter
from app.main import app
from app.models import AuditEvent, CustomerPin, Subscription, User, VerificationRequest, utcnow
from app.pins import MAX_FAILURES, matches_pin, set_pin
from app.security import hash_password

CUSTOMER_PIN = "018326"


@pytest.fixture
def portal():
    limiter.reset()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    with TestSession() as db:
        first = User(
            phone="71234567",
            full_name="Cliente Uno",
            role="customer",
        )
        second = User(
            phone="76543210",
            full_name="Cliente Dos",
            role="customer",
        )
        set_pin(first, CUSTOMER_PIN)
        set_pin(second, CUSTOMER_PIN)
        admin = User(
            email="admin@example.test",
            full_name="Administrador",
            password_hash=hash_password("admin-test-password"),
            role="admin",
        )
        db.add_all([first, second, admin])
        db.flush()
        first_subscription = Subscription(
            customer_id=first.id,
            provider="Netflix",
            account_label="Asignación Uno",
            plan_label="Plan de prueba",
            is_active=True,
        )
        second_subscription = Subscription(
            customer_id=second.id,
            provider="Netflix",
            account_label="Asignación Dos",
            plan_label="Plan de prueba",
            is_active=True,
        )
        db.add_all([first_subscription, second_subscription])
        db.flush()
        db.add(
            VerificationRequest(
                customer_id=second.id,
                subscription_id=second_subscription.id,
                status="pending",
                summary="solicitud privada de otra persona",
            )
        )
        db.commit()
        first_id = first.id
        first_subscription_id = first_subscription.id

    def override_get_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestSession, first_id, first_subscription_id
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def form_csrf(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match is not None
    return match.group(1)


def login(client: TestClient, identifier: str = "71234567", password: str = "", *, pin: str = CUSTOMER_PIN) -> str:
    admin = "@" in identifier
    response = client.get("/login?admin=true" if admin else "/login")
    token = form_csrf(response.text)
    response = client.post(
        "/login",
        data={"email": identifier, "password": password, "csrf": token} if admin else {"phone": identifier, "pin": pin, "csrf": token},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return form_csrf(client.get("/dashboard").text)


def test_dashboard_requires_authentication(portal):
    client, _, _, _ = portal
    response = client.get("/dashboard", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_customer_isolation_and_forged_ids(portal):
    client, TestSession, first_id, first_subscription_id = portal
    csrf = login(client)

    dashboard = client.get("/dashboard")
    assert "Asignación Uno" in dashboard.text
    assert "Asignación Dos" not in dashboard.text
    assert "solicitud privada de otra persona" not in dashboard.text

    response = client.post(
        "/requests",
        data={
            "summary": "Necesito soporte con mi acceso",
            "csrf": csrf,
            "customer_id": "2",
            "subscription_id": "2",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    with TestSession() as db:
        created = db.scalar(
            select(VerificationRequest).where(
                VerificationRequest.summary == "Necesito soporte con mi acceso"
            )
        )
        assert created is not None
        assert created.customer_id == first_id
        assert created.subscription_id == first_subscription_id


def test_customer_cannot_open_admin_panel(portal):
    client, _, _, _ = portal
    login(client)
    response = client.get("/admin", follow_redirects=False)
    assert response.status_code == 403


def test_admin_panel_renders_for_admin(portal):
    client, _, _, _ = portal
    login(client, "admin@example.test", "admin-test-password")
    response = client.get("/admin")
    assert response.status_code == 200
    assert "Administración" in response.text
    assert "71234567" in response.text
    assert 'name="password"' not in response.text
    assert 'name="email"' not in response.text
    assert 'type="tel" name="phone"' in response.text
    assert 'MEDEIROS' in response.text
    assert 'logo-fondo-negro.jpeg' in response.text


def test_pin_receipt_supports_old_server_context_and_hides_empty_copy_button():
    template = app.state.templates.get_template("pin_issued.html")
    context = {
        "request": Request({"type": "http", "app": app}),
        "user": User(full_name="Administrador"),
        "client": User(id=10, full_name="Cliente", phone="70000000"),
        "csrf_token": "test",
    }
    legacy = template.render(**context, temporary_pin="000172")
    assert 'id="issued-pin">000172<' in legacy and 'id="copy-pin"' in legacy
    assert "<h1>PIN temporal</h1>" in legacy and "versión anterior" in legacy
    for fields in ({}, {"issued_pin": None}, {"issued_pin": ""}, {"issued_pin": "12345"}, {"issued_pin": "••••••"}):
        html = template.render(**context, **fields)
        assert "No se pudo mostrar el PIN" in html
        assert 'id="copy-pin"' not in html and "pin-receipt.js" not in html


def test_customer_created_with_permanent_pin_and_direct_repeat_login(portal):
    client, TestSession, _, _ = portal
    login(client, "admin@example.test", "admin-test-password")
    csrf = form_csrf(client.get("/admin").text)
    form = {
        "full_name": "Cliente Nuevo",
        "phone": "+591 7123-4567",
        "csrf": csrf,
    }

    accepted = client.post(
        "/admin/clients",
        data=form,
        follow_redirects=False,
    )
    assert accepted.status_code == 200
    assert "no-store" in accepted.headers["cache-control"]
    assert "<h1>PIN permanente</h1>" in accepted.text and 'id="copy-pin"' in accepted.text
    generated = re.search(r'id="issued-pin">([0-9]{6})<', accepted.text).group(1)
    assert generated not in str(accepted.url)
    assert "issued-pin" not in client.get("/admin").text
    assert "issued-pin" not in client.post("/admin/clients", data=form).text
    with TestSession() as db:
        created = db.scalar(select(User).where(User.phone == "59171234567"))
        assert created is not None
        assert created.email is None
        assert created.password_hash is None
        assert matches_pin(created.pin, generated)
        assert created.pin.pin_hash.startswith("$argon2") and created.pin.expires_at is None
        assert not created.pin.claimed
        version = created.pin.version

    client.post("/logout", data={"csrf": csrf})
    for _ in range(2):
        form = {"csrf": form_csrf(client.get("/login").text), "phone": "591 7123 4567", "pin": generated}
        response = client.post("/login", data=form, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/dashboard"
        dashboard = client.get("/dashboard")
        assert "Cliente Nuevo" in dashboard.text and "No tiene suscripciones vigentes" in dashboard.text
        assert 'href="/pin"' in dashboard.text
        client.post("/logout", data={"csrf": form_csrf(dashboard.text)})
    with TestSession() as db:
        saved = db.get(CustomerPin, created.id)
        assert saved.version == version and saved.is_permanent
        assert matches_pin(saved, generated)
        events = db.scalars(select(AuditEvent.action).where(AuditEvent.entity_id == created.id)).all()
        assert events.count("login") == 2 and "pin_issued" in events and "pin_changed" not in events


def test_customer_login_requires_six_ascii_digits_and_locks_after_five_failures(portal):
    client, TestSession, first_id, _ = portal
    form = {"csrf": form_csrf(client.get("/login").text), "phone": "71234567"}
    for fields in ({}, {"pin": "18326"}, {"pin": "01832a"}, {"pin": "０１８３２６"}, {"pin": "0018326"}):
        assert client.post("/login", data={**form, **fields}).status_code == 401
    with TestSession() as db:
        assert db.get(CustomerPin, first_id).failed_attempts == 0
    limiter.reset()
    for _ in range(MAX_FAILURES):
        result = client.post("/login", data={**form, "pin": "888888"})
        assert result.status_code == 401
    assert client.post("/login", data={**form, "pin": CUSTOMER_PIN}).status_code == 401
    assert client.get("/dashboard").url.path == "/login"
    with TestSession() as db:
        pin = db.get(CustomerPin, first_id)
        assert pin.failed_attempts == 5 and pin.locked_until > utcnow() + timedelta(minutes=14)
        pin.locked_until = utcnow() - timedelta(seconds=1)
        db.commit()
    login(client)
    with TestSession() as db:
        pin = db.get(CustomerPin, first_id)
        assert not pin.failed_attempts and pin.locked_until is None


def test_existing_customer_needs_admin_issuance_and_keeps_leading_zeroes(portal, monkeypatch):
    client, TestSession, first_id, sub_id = portal
    with TestSession() as db:
        db.delete(db.get(CustomerPin, first_id))
        db.commit()
    form = {"csrf": form_csrf(client.get("/login").text), "phone": "71234567", "pin": CUSTOMER_PIN}
    assert client.post("/login", data=form).status_code == 401
    assert client.post("/pin", data={**form, "new_pin": CUSTOMER_PIN, "confirm_pin": CUSTOMER_PIN}).url.path == "/login"
    token = login(client, "admin@example.test", "admin-test-password")
    assert "Generar PIN" in client.get("/admin").text
    url = f"/admin/clients/{first_id}/pin"
    form = {"csrf": token, "version": 0}
    assert "issued-pin" not in client.post(url, data={**form, "csrf": "bad"}).text
    monkeypatch.setattr("app.pins.secrets.randbelow", lambda size: 172)
    result = client.post(url, data=form)
    assert 'id="issued-pin">000172<' in result.text
    assert "ya cambió" in client.post(url, data=form).text
    assert "000172" not in client.get("/admin").text
    with TestSession() as db:
        assert db.get(Subscription, sub_id).customer_id == first_id
        assert db.get(CustomerPin, first_id).is_permanent
    assert "PIN permanente" in client.get("/admin").text
    client.post("/logout", data={"csrf": token})
    future = utcnow() + timedelta(days=365)
    monkeypatch.setattr("app.pins.utcnow", lambda: future)
    login(client, pin="000172")
    assert "Asignación Uno" in client.get("/dashboard").text


def test_pin_reset_admin_only_revokes_sessions_and_issues_different_permanent_pin(portal, monkeypatch):
    client, TestSession, first_id, _ = portal
    url = f"/admin/clients/{first_id}/pin"
    csrf = login(client)
    assert client.post(url, data={"csrf": csrf, "version": 1}).status_code == 403
    with TestClient(app) as admin:
        token = login(admin, "admin@example.test", "admin-test-password")
        # The first random draw matches the old PIN. A reset must pick a different value.
        draws = iter([int(CUSTOMER_PIN), 813927])
        monkeypatch.setattr("app.pins.secrets.randbelow", lambda size: next(draws))
        result = admin.post(url, data={"csrf": token, "version": 1})
        assert 'id="issued-pin">813927<' in result.text
        assert client.get("/dashboard").url.path == "/login"
        form = {"csrf": form_csrf(client.get("/login").text), "phone": "71234567", "pin": CUSTOMER_PIN}
        assert client.post("/login", data=form).status_code == 401
        for _ in range(2):
            token = login(client, pin="813927")
            assert client.get("/dashboard").url.path == "/dashboard"
            client.post("/logout", data={"csrf": token})
        with TestSession() as db:
            record = db.get(CustomerPin, first_id)
            assert record.is_permanent and record.version == 2 and record.failed_attempts == 0


def test_personal_pin_change_requires_current_pin_and_revokes_other_sessions(portal):
    client, _, _, _ = portal
    token = login(client)
    form = {"csrf": token, "new_pin": "490738", "confirm_pin": "490738"}
    assert 'name="current_pin"' in client.get("/pin").text
    for invalid in ({"csrf": "bad"}, {"confirm_pin": "123456"}, {"new_pin": CUSTOMER_PIN, "confirm_pin": CUSTOMER_PIN},
                    {"new_pin": "１２３４５６", "confirm_pin": "１２３４５６"}):
        assert client.post("/pin", data={**form, "current_pin": CUSTOMER_PIN, **invalid}).status_code == 400
    assert client.post("/pin", data=form).status_code == 401
    assert client.post("/pin", data={**form, "current_pin": "000000"}).status_code == 401
    with TestClient(app) as other:
        login(other)
        response = client.post("/pin", data={**form, "current_pin": CUSTOMER_PIN})
        assert response.url.path == "/dashboard"
        assert other.get("/dashboard").url.path == "/login"
        fields = {"csrf": form_csrf(other.get("/login").text), "phone": "71234567", "pin": CUSTOMER_PIN}
        assert other.post("/login", data=fields).status_code == 401
        login(other, pin="490738")
        assert other.get("/dashboard").url.path == "/dashboard"


def test_legacy_used_or_expired_pins_require_reset(portal):
    client, TestSession, first_id, _ = portal
    fields = {"csrf": form_csrf(client.get("/login").text), "phone": "71234567", "pin": CUSTOMER_PIN}
    for claimed, minutes in ((True, 10), (False, -1)):
        with TestSession() as db:
            pin = db.get(CustomerPin, first_id)
            pin.claimed = claimed
            pin.expires_at = utcnow() + timedelta(minutes=minutes)
            db.commit()
        assert client.post("/login", data=fields).status_code == 401
        assert client.get("/dashboard").url.path == "/login"


def test_customer_login_form_and_brand(portal):
    client, _, _, _ = portal
    page = client.get("/login")
    assert 'name="email"' not in page.text and 'type="tel" name="phone"' in page.text
    assert 'name="password"' not in page.text
    assert 'name="pin" inputmode="numeric"' in page.text
    assert 'name="pin"' not in client.get("/login?admin=true").text
    assert 'Medeiros Servicios Digitales' in page.text
    icon = client.get("/favicon.ico")
    assert icon.status_code == 200 and icon.headers["content-type"] == "image/jpeg"
    for color in ("blanco", "negro"):
        logo = f"/static/image/logo-fondo-{color}.jpeg"
        assert logo in page.text
        assert client.get(logo).headers["content-type"] == "image/jpeg"
    assert 'name="email"' in client.get("/login?admin=true").text
    login(client, "7123-4567")
    assert "Asignación Uno" in client.get("/dashboard").text


@pytest.mark.parametrize("admin", [False, True])
@pytest.mark.parametrize(("method", "stage"), [("scalar", "consultar_usuario"), ("commit", "registrar_acceso")])
def test_login_database_failure_is_private_and_retryable(portal, monkeypatch, caplog, admin, method, stage):
    client, TestSession, _, _ = portal
    fields = {"email": "admin@example.test", "password": "admin-test-password"} if admin else {"phone": "71234567", "pin": CUSTOMER_PIN}
    fields["csrf"] = form_csrf(client.get("/login?admin=true" if admin else "/login").text)

    def fail(*args, **kwargs):
        raise OperationalError("private-query", fields, Exception(2006, "private-driver-message"))

    with monkeypatch.context() as patch:
        patch.setattr(TestSession.class_, method, fail)
        result = client.post("/login", data=fields, follow_redirects=False)
    assert result.status_code == 503 and "No se pudo completar el ingreso" in result.text
    assert ('name="password"' in result.text) == admin
    assert f"login_error etapa={stage} tipo=OperationalError codigo=2006" in caplog.text
    assert all(s not in caplog.text for s in (*fields.values(), "private-driver-message", "private-query"))
    assert client.get("/dashboard", follow_redirects=False).headers["location"] == "/login"
    fields["csrf"] = form_csrf(result.text)
    assert client.post("/login", data=fields).url.path == ("/admin" if admin else "/dashboard")


def test_customer_rejects_invalid_phone_and_duplicates(portal):
    client, TestSession, first_id, _ = portal
    csrf = login(client, "admin@example.test", "admin-test-password")
    form = {"csrf": csrf, "full_name": "Otra persona"}
    for phone in ["12345", "7123a4567", "1234567890123456", "a@example.test", "7123-4567"]:
        result = client.post("/admin/clients", data={**form, "phone": phone})
        assert 'role="alert"' in result.text

    result = client.post(f"/admin/clients/{first_id}/edit", data={**form, "phone": "(7654) 3210"})
    assert "ya está registrado" in result.text
    with TestSession() as db:
        assert db.get(User, first_id).phone == "71234567"
        assert db.get(User, first_id).full_name == "Cliente Uno"
        assert len(db.scalars(select(User)).all()) == 3


def test_migrated_client_can_be_assigned_phone_without_losing_subscription(portal):
    client, TestSession, first_id, _ = portal
    with TestSession() as db:
        old = db.get(User, first_id)
        old.email = "old@example.test"
        old.phone = None
        db.commit()

    page = client.get("/login")
    token = form_csrf(page.text)
    for values in [{"email": "old@example.test"}, {"phone": "old@example.test"}, {"phone": "----"}]:
        response = client.post("/login", data={**values, "csrf": token})
        assert response.status_code == 401
        assert response.text.count('role="alert"') == 1

    csrf = login(client, "admin@example.test", "admin-test-password")
    page = client.get("/admin")
    assert "Falta celular" in page.text and "old@example.test" not in page.text
    result = client.post(f"/admin/clients/{first_id}/edit", data={
        "full_name": "Cliente Uno", "phone": "7000 1122", "csrf": csrf,
    })
    assert "70001122" in result.text and "Falta celular" not in result.text
    client.post("/logout", data={"csrf": csrf})
    login(client, "7000-1122")
    assert "Asignación Uno" in client.get("/dashboard").text


def test_updated_phone_replaces_old_access_and_inactive_users_cannot_login(portal):
    client, TestSession, first_id, _ = portal
    csrf = login(client, "admin@example.test", "admin-test-password")
    form = {"csrf": csrf, "phone": "7100-0222", "full_name": "Cliente Uno"}
    response = client.post(f"/admin/clients/{first_id}/edit", data={**form, "csrf": "invalid"})
    assert "Formulario invalido" in response.text
    with TestSession() as db:
        assert db.get(User, first_id).phone == "71234567"
    client.post(f"/admin/clients/{first_id}/edit", data=form)
    client.post("/logout", data={"csrf": csrf})
    token = form_csrf(client.get("/login").text)
    credentials = {"phone": "71234567", "pin": CUSTOMER_PIN, "csrf": token}
    assert client.post("/login", data=credentials).status_code == 401
    csrf = login(client, "71000222")
    client.post("/logout", data={"csrf": csrf})
    with TestSession() as db:
        db.get(User, first_id).is_active = False
        db.commit()
    token = form_csrf(client.get("/login").text)
    assert client.post("/login", data={**credentials, "phone": "71000222", "csrf": token}).status_code == 401


def test_admin_search_uses_assigned_names_and_only_offers_active_clients(portal):
    client, TestSession, first_id, sub_id = portal
    with TestSession() as db:
        db.get(User, first_id).full_name = 'José "Pepe"'
        other = User(full_name='José "Pepe"', phone="71111111")
        db.add_all([other, User(full_name="Inactivo", phone="72222222", is_active=False)])
        db.add(Subscription(provider="Disney", account_label="Sin cliente"))
        db.commit()

    token = login(client, "admin@example.test", "admin-test-password")
    page = client.get("/admin").text
    assert page.index('id="suscripciones"') < page.index("Registrar suscripción") < page.index("Registrar cliente")
    assert page.index("Historial de solicitudes") < page.index("Directorio")
    assert 'class="subscription-search"' in page and 'data-customer-name=""' in page
    name = "José &#34;Pepe&#34;"
    assert f'id="suscripcion-{sub_id}" data-customer-name="{name}"' in page
    registration = page.split('id="registrar-suscripcion"', 1)[1].split("</form>", 1)[0]
    assert 'id="customer-search"' in registration and registration.count('name="customer_id"') == 1
    assert f'value="{first_id}">{name} · 71234567' in registration
    assert f'value="{other.id}">{name} · 71111111' in registration
    assert "Sin asignar" in registration and "Inactivo" not in registration
    client.post(f"/admin/subscriptions/{sub_id}/toggle", data={"csrf": token})
    archive = client.get("/admin/historico").text
    assert 'class="subscription-search"' in archive and f'data-customer-name="{name}"' in archive


def test_registration_reuses_saved_emails_by_service_across_customers(portal):
    client, TestSession, first_id, _ = portal
    token = login(client, "admin@example.test", "admin-test-password")
    form = {"csrf": token, "providers": ["Disney"], "email_disney": "series@example.com",
            "start_date": date.today().isoformat(), "months_paid": "1"}
    first = client.post("/admin/subscriptions", data={**form, "customer_id": str(first_id)})
    assert 'list="emails-disney"' in first.text and '<option value="series@example.com">' in first.text
    with TestSession() as db:
        disney = db.scalar(select(Subscription).where(Subscription.provider == "Disney"))
        second = db.scalar(select(User).where(User.phone == "76543210"))
        disney.is_active = False
        db.add(Subscription(provider="Netflix", account_label="Pausada", account_email="cine@example.org",
                            is_active=False))
        db.commit()

    page = client.get("/admin").text
    assert f'id="suscripcion-{disney.id}"' not in page
    assert '<option value="series@example.com">' in page
    page = client.post("/admin/subscriptions", data={
        **form, "customer_id": str(second.id), "email_disney": "Series@example.com",
    }).text
    disney_list = page.split('<datalist id="emails-disney">')[1].split("</datalist>")[0]
    netflix_list = page.split('<datalist id="emails-netflix">')[1].split("</datalist>")[0]
    assert disney_list.count("<option") == 1 and "Series@example.com" in disney_list
    assert netflix_list.count("<option") == 1 and "cine@example.org" in netflix_list
    assert "emails-flujo" not in page
    with TestSession() as db:
        owners = db.scalars(select(Subscription.customer_id).where(Subscription.provider == "Disney"))
        assert set(owners) == {first_id, second.id}
    client.post("/logout", data={"csrf": token})
    login(client, "76543210")
    dashboard = client.get("/dashboard").text
    assert "datalist" not in dashboard and "admin-search.js" not in dashboard
    assert "series@example.com" not in dashboard.lower() and "cine@example.org" not in dashboard


def test_multiple_services_in_one_purchase_and_independent_edits(portal):
    client, TestSession, first_id, existing_id = portal
    token = login(client, "admin@example.test", "admin-test-password")
    page = client.get("/admin").text
    assert 'name="plan_label"' not in page and 'name="account_label"' not in page
    assert 'name="expires_at"' not in page and 'name="months_paid"' in page
    for service in ("Netflix", "Disney", "HBO MAX", "Flujo TV", "YouTube", "Spotify"):
        assert f'name="providers" value="{service}"' in page
    assert "Cliente Uno · 71234567" in page
    purchase = {
        "csrf": token, "customer_id": str(first_id), "providers": ["Disney", "HBO MAX", "Flujo TV", "Disney"],
        "username_flujo": "tv.demo23", "email_disney": "disney@example.com", "email_hbo": "max@example.com",
        "start_date": "2028-01-31", "months_paid": "1", "expires_at": "2099-01-01",
    }
    result = client.post("/admin/subscriptions", data=purchase)
    assert result.status_code == 200 and "29/02/2028" in result.text
    with TestSession() as db:
        subs = {sub.provider: sub for sub in db.get(User, first_id).subscriptions}
        assert len(db.get(User, first_id).subscriptions) == 4
        assert set(subs) == {"Netflix", "Disney", "HBO MAX", "Flujo TV"}
        assert subs["Netflix"].id == existing_id
        assert subs["Disney"].account_email == "disney@example.com"
        assert subs["HBO MAX"].account_email == "max@example.com"
        assert subs["Flujo TV"].account_email is None
        assert subs["Flujo TV"].account_username == "tv.demo23"
        assert subs["Disney"].start_date == date(2028, 1, 31)
        assert subs["Disney"].expires_at == datetime(2028, 2, 29)
        assert subs["Disney"].months_paid == 1
        disney_id = subs["Disney"].id
        hbo_id = subs["HBO MAX"].id
    response = client.post(f"/admin/subscriptions/{disney_id}/edit", data={
        "csrf": token, "provider": "Disney", "customer_id": str(first_id), "account_email": "new@example.com",
        "start_date": "2028-01-31", "months_paid": "2",
    })
    assert "31/03/2028" in response.text
    with TestSession() as db:
        assert db.get(Subscription, disney_id).account_email == "new@example.com"
        assert db.get(Subscription, hbo_id).account_email == "max@example.com"
        assert db.get(Subscription, disney_id).expires_at == datetime(2028, 3, 31)
        assert db.get(Subscription, hbo_id).expires_at == datetime(2028, 2, 29)


def test_invalid_subscription_does_not_create_partial_records(portal):
    client, TestSession, first_id, _ = portal
    token = login(client, "admin@example.test", "admin-test-password")
    valid = {"csrf": token, "providers": ["Disney"], "customer_id": str(first_id), "email_disney": "d@example.com",
             "start_date": "2028-01-31", "months_paid": "1"}
    for change in ({"email_disney": ""}, {"email_disney": "wrong"},
                   {"providers": ["Netflix", "Disney"]},
                   {"providers": ["Netflix", "Disney"], "email_netflix": "D@example.com"},
                   {"providers": []}, {"providers": ["Netflix", "Otro"]}, {"customer_id": "3"},
                   {"months_paid": "-1"}, {"months_paid": "1.5"}, {"months_paid": "0"},
                   {"start_date": "2027-02-29"}, {"csrf": "wrong"}):
        response = client.post("/admin/subscriptions", data={**valid, **change})
        assert 'role="alert"' in response.text
    with TestSession() as db:
        assert len(db.scalars(select(Subscription)).all()) == 2


def test_customer_selects_only_owned_current_services(portal):
    client, TestSession, first_id, _ = portal
    today = date.today()
    with TestSession() as db:
        def service(provider, start, expiry):
            sub = Subscription(provider=provider, account_label=provider, customer_id=first_id,
                               start_date=start, months_paid=1, expires_at=datetime.combine(expiry, datetime.min.time()))
            db.add(sub)
            db.flush()
            return sub.id

        current = service("Disney", today, today + timedelta(days=30))
        future = service("Flujo TV", today + timedelta(days=1), today + timedelta(days=31))
        expired = service("HBO MAX", today - timedelta(days=30), today)
        db.commit()
    csrf = login(client)
    page = client.get("/dashboard").text
    assert "Disney" in page and "Programada" not in page and "Vencida" not in page
    assert "HBO MAX" not in page and "Flujo TV" not in page
    assert "Plan de prueba" not in page and "Asignación Dos" not in page
    assert f'<option value="{current}">' in page
    assert f'<option value="{future}">' not in page and f'<option value="{expired}">' not in page
    for sub_id in (2, future, expired, current):
        result = client.post("/requests", data={
            "csrf": csrf, "summary": "Consulta de mi servicio", "subscription_id": str(sub_id)
        })
        if sub_id != current:
            assert 'role="alert"' in result.text
    with TestSession() as db:
        requests = db.scalars(select(VerificationRequest).where(VerificationRequest.customer_id == first_id)).all()
        assert len(requests) == 1 and requests[0].subscription_id == current


def test_assign_existing_service_and_keep_historical_expiry(portal):
    client, TestSession, first_id, existing_id = portal
    token = login(client, "admin@example.test", "admin-test-password")
    with TestSession() as db:
        date_before = datetime(2029, 9, 23, 17, 30)
        db.get(Subscription, existing_id).expires_at = date_before
        db.commit()
    response = client.post(f"/admin/subscriptions/{existing_id}/edit", data={
        "csrf": token, "provider": "Netflix", "customer_id": "2", "account_email": "n@example.com", "start_date": "", "months_paid": "",
    })
    assert "23/09/2029" in response.text
    with TestSession() as db:
        assert db.get(Subscription, existing_id).expires_at == date_before
        assert len(db.get(User, 2).subscriptions) == 2
        assert not db.get(User, first_id).subscriptions


def test_phone_alone_never_admits_an_administrator(portal):
    client, TestSession, _, _ = portal
    with TestSession() as db:
        admin = db.scalar(select(User).where(User.role == "admin"))
        admin.phone = "77777777"
        db.commit()
    token = form_csrf(client.get("/login?admin=true").text)
    for fields in ({"phone": "77777777"}, {"email": "admin@example.test"},
                   {"email": "admin@example.test", "password": "wrong"},
                   {"email": "admin@example.test", "phone": "71234567"}):
        assert client.post("/login", data={**fields, "csrf": token}).status_code == 401
    assert client.get("/admin", follow_redirects=False).status_code == 303
    login(client, "admin@example.test", "admin-test-password")
    assert client.get("/admin").status_code == 200


def test_service_tabs_and_private_emails(portal):
    client, TestSession, first_id, _ = portal
    token = login(client, "admin@example.test", "admin-test-password")
    response = client.post("/admin/subscriptions", data={
        "csrf": token, "providers": ["Disney", "Netflix"], "customer_id": str(first_id),
        "email_netflix": "cine@example.com", "email_disney": "series@example.com",
        "email_hbo": "ignored@example.com", "start_date": date.today().isoformat(), "months_paid": "4",
    })
    assert response.status_code == 200
    assert "cine@example.com" in response.text and "series@example.com" in response.text
    assert "ignored@example.com" not in response.text
    with TestSession() as db:
        assert len(db.get(User, first_id).subscriptions) == 3
    client.post("/logout", data={"csrf": token})
    login(client)
    dashboard = client.get("/dashboard")
    assert "cine@example.com" not in dashboard.text and "series@example.com" not in dashboard.text
    admin_tabs = ("netflix", "disney", "hbo", "flujo", "youtube", "spotify")
    for page, slugs in ((response, admin_tabs), (dashboard, ("netflix", "disney"))):
        assert page.text.count('role="tab"') == len(slugs)
        for slug in slugs:
            assert f'aria-controls="servicio-{slug}"' in page.text
            assert f'id="servicio-{slug}" role="tabpanel"' in page.text
    assert client.get("/static/js/service-tabs.js").status_code == 200


def test_flujo_only_accepts_username_and_email_services_require_address(portal):
    client, TestSession, first_id, _ = portal
    token = login(client, "admin@example.test", "admin-test-password")
    page = client.get("/admin").text
    assert 'name="username_flujo"' in page and "Usuario de Flujo TV" in page
    assert 'name="email_flujo"' not in page and "Correo de Flujo TV" not in page
    form = {"csrf": token, "customer_id": str(first_id), "providers": ["Flujo TV"],
            "start_date": date.today().isoformat(), "months_paid": "1"}
    for values in ({"email_flujo": "tv@example.com"}, {"username_flujo": "  "},
                   {"username_flujo": "tv@example.com"}, {"username_flujo": "x" * 121}):
        result = client.post("/admin/subscriptions", data={**form, **values})
        assert 'role="alert"' in result.text
    for name in ("Netflix", "Disney", "HBO MAX", "YouTube", "Spotify"):
        response = client.post("/admin/subscriptions", data={
            **form, "providers": ["Flujo TV", name], "username_flujo": "usuario_tv",
        })
        assert f"correo válido para {name}" in response.text
    with TestSession() as db:
        assert len(db.get(User, first_id).subscriptions) == 1
    result = client.post("/admin/subscriptions", data={
        **form, "username_flujo": "  usuario_tv  ", "email_flujo": "ignored@example.com",
    })
    assert "usuario_tv" in result.text and "ignored@example.com" not in result.text
    with TestSession() as db:
        servicio = db.scalar(select(Subscription).where(Subscription.provider == "Flujo TV"))
        assert servicio.account_username == "usuario_tv" and servicio.account_email is None
    client.post("/logout", data={"csrf": token})
    login(client)
    dashboard = client.get("/dashboard").text
    assert "Flujo TV" in dashboard and "usuario_tv" not in dashboard


def test_youtube_spotify_registration_edit_and_history(portal):
    client, TestSession, first_id, original_id = portal
    token = login(client, "admin@example.test", "admin-test-password")
    form = {
        "csrf": token, "customer_id": str(first_id), "providers": ["YouTube", "Spotify"],
        "start_date": date.today().isoformat(), "months_paid": "2",
        "email_youtube": "video@example.org", "email_spotify": "music@example.org",
    }
    invalid = client.post("/admin/subscriptions", data={**form, "email_spotify": "VIDEO@example.org"})
    assert "Usa un correo diferente" in invalid.text
    with TestSession() as db:
        assert len(db.get(User, first_id).subscriptions) == 1

    page = client.post("/admin/subscriptions", data=form)
    assert page.url.fragment == "servicio-youtube"
    for key in ("youtube", "spotify"):
        assert f'id="account-{key}" name="email_{key}"' in page.text
        assert form[f"email_{key}"] in page.text
    with TestSession() as db:
        subs = {s.provider: s for s in db.get(User, first_id).subscriptions}
        assert subs["Netflix"].id == original_id
        assert subs["YouTube"].account_email == "video@example.org"
        assert subs["Spotify"].account_email == "music@example.org"
        assert subs["YouTube"].months_paid == subs["Spotify"].months_paid == 2
        youtube_id = subs["YouTube"].id
        spotify_id = subs["Spotify"].id

    edited = client.post(f"/admin/subscriptions/{spotify_id}/edit", data={
        "csrf": token, "customer_id": str(first_id), "provider": "Spotify",
        "account_email": "radio@example.org", "start_date": form["start_date"], "months_paid": "3",
    })
    assert "radio@example.org" in edited.text and "video@example.org" in edited.text
    client.post(f"/admin/subscriptions/{youtube_id}/toggle", data={"csrf": token})
    history = client.get("/admin/historico").text
    assert 'id="servicio-youtube"' in history and 'id="servicio-spotify"' in history
    assert "video@example.org" in history and "radio@example.org" not in history
    client.post("/logout", data={"csrf": token})
    login(client)
    panel = client.get("/dashboard").text
    assert 'id="tab-spotify"' in panel and 'id="tab-youtube"' not in panel
    assert "radio@example.org" not in panel and "video@example.org" not in panel


def test_switch_provider_clears_previous_identifier(portal):
    client, TestSession, first_id, sub_id = portal
    csrf = login(client, "admin@example.test", "admin-test-password")
    url = f"/admin/subscriptions/{sub_id}/edit"
    form = {"csrf": csrf, "customer_id": str(first_id), "provider": "Flujo TV",
            "account_email": "unused@example.com"}
    assert 'role="alert"' in client.post(url, data=form).text
    result = client.post(url, data={**form, "account_username": "usuario_flujo"})
    assert "usuario_flujo" in result.text
    with TestSession() as db:
        item = db.get(Subscription, sub_id)
        assert item.account_username == "usuario_flujo" and item.account_email is None
    form.update(provider="HBO MAX", account_username="usuario_flujo", account_email="")
    assert 'role="alert"' in client.post(url, data=form).text
    client.post(url, data={**form, "account_email": "max@example.com"})
    with TestSession() as db:
        item = db.get(Subscription, sub_id)
        assert item.account_username is None and item.account_email == "max@example.com"


def test_pause_history_and_reactivate(portal):
    client, _, _, sub_id = portal
    token = login(client, "admin@example.test", "admin-test-password")
    assert 'href="/admin/historico"' in client.get("/admin").text
    assert "Asignación Uno" not in client.get("/admin/historico").text
    url = f"/admin/subscriptions/{sub_id}/toggle"
    page = client.post(url, data={"csrf": token}).text
    assert "Asignación Uno" not in page and f'href="#suscripcion-{sub_id}"' not in page
    history = client.get("/admin/historico").text
    assert "Histórico" in history and "Asignación Uno" in history and "Pausada" in history
    assert "Asignación Dos" not in history
    invalid = client.post(f"/admin/subscriptions/{sub_id}/edit", data={"csrf": token, "provider": "Flujo TV"})
    assert invalid.url.path == "/admin/historico" and "Ingresa el nombre de usuario" in invalid.text
    client.post("/logout", data={"csrf": token})
    user_token = login(client)
    page = client.get("/dashboard").text
    assert "No tiene suscripciones vigentes" in page
    assert "Asignación Uno" not in page and 'role="tab"' not in page and 'action="/requests"' not in page
    assert client.get("/admin/historico").status_code == 403
    client.post("/logout", data={"csrf": user_token})
    token = login(client, "admin@example.test", "admin-test-password")
    assert "Asignación Uno" in client.post(url, data={"csrf": token}).text
    assert "Asignación Uno" not in client.get("/admin/historico").text


def test_expired_and_future_subscriptions_and_support(portal):
    client, TestSession, first_id, sub_id = portal
    today = date.today()
    with TestSession() as db:
        sub = db.get(Subscription, sub_id)
        sub.start_date = today - timedelta(days=31)
        sub.months_paid = 1
        sub.expires_at = datetime.combine(today, datetime.min.time())
        db.add(Subscription(provider="Disney", account_label="Programada Disney", customer_id=first_id,
                            start_date=today + timedelta(days=5), months_paid=1,
                            expires_at=datetime.combine(today + timedelta(days=35), datetime.min.time())))
        db.commit()
    token = login(client, "admin@example.test", "admin-test-password")
    main = client.get("/admin").text
    assert "Asignación Uno" not in main and "Programada Disney" in main
    history = client.get("/admin/historico").text
    assert "Asignación Uno" in history and "Vencida" in history and "Programada Disney" not in history
    client.post("/logout", data={"csrf": token})
    user_token = login(client)
    dashboard = client.get("/dashboard").text
    assert "No tiene suscripciones vigentes" in dashboard
    assert "Disney" not in dashboard and "Asignación Uno" not in dashboard
    client.post("/logout", data={"csrf": user_token})
    token = login(client, "admin@example.test", "admin-test-password")
    result = client.post(f"/admin/subscriptions/{sub_id}/edit", data={
        "csrf": token, "provider": "Netflix", "customer_id": str(first_id), "account_email": "netflix@example.com",
        "start_date": today.isoformat(), "months_paid": "2",
    })
    assert "Asignación Uno" in result.text and "Asignación Uno" not in client.get("/admin/historico").text
    client.post("/logout", data={"csrf": token})
    user_token = login(client)
    result = client.post("/requests", data={"csrf": user_token, "summary": "Consulta sobre una cuenta"})
    assert "Consulta sobre una cuenta" in result.text
    with TestSession() as db:
        request = db.scalar(select(VerificationRequest).where(VerificationRequest.customer_id == first_id))
        assert request.subscription_id == sub_id
