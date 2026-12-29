import json
import re
import secrets

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app import main as web
from app import predeploy, railway
from app.config import DEVELOPMENT_KEY, Settings
from app.database import Base
from app.main import health
from app.models import User
from app.security import hash_password, verify_password


def deployment(**overrides):
    values = {
        "environment": "development", "railway_project_id": "test", "cookie_secure": False,
        "secret_key": secrets.token_urlsafe(48),
        "database_url": "mysql://example:x%40y@mysql.railway.internal:3306/railway?charset=utf8mb4",
    }
    return Settings(_env_file=None, **{**values, **overrides})


def test_railway_selects_pymysql_and_secure_sessions():
    config = deployment()
    assert config.environment == "production" and config.cookie_secure
    assert config.database_url == "mysql+pymysql://example:x%40y@mysql.railway.internal:3306/railway?charset=utf8mb4"
    assert deployment(database_url=config.database_url).database_url == config.database_url
    local = deployment(railway_project_id=None, database_url="sqlite:///./local.db")
    assert not local.cookie_secure and local.database_url == "sqlite:///./local.db"


@pytest.mark.parametrize("overrides", [
    {"secret_key": DEVELOPMENT_KEY}, {"secret_key": "short"}, {"secret_key": "replace-with-a-random-secret-of-at-least-32-bytes"},
    {"database_url": "sqlite:///./local.db"}, {"database_url": "${{MySQL.MYSQL_URL}}"},
])
def test_railway_rejects_missing_private_database_or_secret(overrides):
    with pytest.raises(ValidationError) as exc:
        deployment(**overrides)
    assert "x%40y" not in str(exc.value)


def test_railway_variables_create_one_admin_only(monkeypatch, capsys):
    password = secrets.token_urlsafe(24)
    monkeypatch.setattr("builtins.input", lambda _: " Admin@Example.org ")
    monkeypatch.setattr(railway, "getpass", lambda _: password)
    railway.main()
    output = capsys.readouterr().out
    assert password not in output
    block = json.loads(output[output.index("{"):])
    assert block["DATABASE_URL"] == "${{MySQL.MYSQL_URL}}"
    assert len(block["SECRET_KEY"]) >= 32
    for key in ("INITIAL_ADMIN_EMAIL", "INITIAL_ADMIN_PASSWORD_HASH"):
        monkeypatch.setenv(key, block[key])
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        predeploy.ensure_admin(db)
        monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "another@example.org")
        predeploy.ensure_admin(db)
        monkeypatch.delenv("INITIAL_ADMIN_EMAIL")
        monkeypatch.delenv("INITIAL_ADMIN_PASSWORD_HASH")
        predeploy.ensure_admin(db)
        user = db.scalars(select(User)).one()
        assert user.role == "admin" and user.email == "admin@example.org"
        assert verify_password(password, user.password_hash)
        assert password not in capsys.readouterr().out
    engine.dispose()


def test_first_deploy_requires_valid_admin_and_health_checks_schema(monkeypatch):
    engine = create_engine("sqlite://")
    with Session(engine) as db:
        assert health(db).status_code == 503
        db.rollback()
        Base.metadata.create_all(engine)
        assert health(db).status_code == 200
        monkeypatch.delenv("INITIAL_ADMIN_EMAIL", raising=False)
        monkeypatch.delenv("INITIAL_ADMIN_PASSWORD_HASH", raising=False)
        with pytest.raises(SystemExit, match="primer administrador"):
            predeploy.ensure_admin(db)
        monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "someone@example.org")
        monkeypatch.setenv("INITIAL_ADMIN_PASSWORD_HASH", "invalid")
        with pytest.raises(SystemExit, match="INITIAL_ADMIN_PASSWORD_HASH"):
            predeploy.ensure_admin(db)
        assert db.scalar(select(User.id)) is None
    engine.dispose()


def test_railway_start_without_predeploy_initializes_empty_database(monkeypatch, tmp_path):
    database = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    password = secrets.token_urlsafe(24)
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "admin@example.org")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD_HASH", hash_password(password))
    monkeypatch.setattr(web.settings, "railway_project_id", "test")
    monkeypatch.setattr(web, "engine", database)

    def session():
        with Session(database, expire_on_commit=False) as db:
            yield db

    def csrf(response):
        return re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)

    monkeypatch.setitem(web.app.dependency_overrides, web.get_db, session)
    assert inspect(database).get_table_names() == []
    with TestClient(web.app, base_url="https://example.org") as client:
        assert client.get("/health").text == "ok"
        assert set(inspect(database).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
        page = client.get("/login?admin=true")
        panel = client.post("/login", data={
            "csrf": csrf(page), "email": "admin@example.org", "password": password,
        })
        assert panel.url.path == "/admin"
        result = client.post("/admin/clients", data={
            "csrf": csrf(panel), "full_name": "Cliente Prueba", "phone": "00000001",
        })
        assert "Cliente Prueba" in result.text

    # Simulate the next deployment with the initial credentials already removed.
    monkeypatch.delenv("INITIAL_ADMIN_EMAIL")
    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD_HASH")
    predeploy.prepare_database(database)
    with TestClient(web.app, base_url="https://example.org") as client:
        result = client.post("/login", data={"csrf": csrf(client.get("/login")), "phone": "00000001"})
        assert result.url.path == "/dashboard" and "No tiene suscripciones vigentes" in result.text
    with Session(database) as db:
        assert db.scalars(select(User.role).order_by(User.id)).all() == ["admin", "customer"]
    database.dispose()


def test_retry_after_missing_initial_admin_settings(monkeypatch):
    database = create_engine("sqlite://")
    monkeypatch.delenv("INITIAL_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD_HASH", raising=False)
    with pytest.raises(SystemExit, match="primer administrador"):
        predeploy.prepare_database(database)
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "admin@example.org")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD_HASH", hash_password(secrets.token_urlsafe(24)))
    predeploy.prepare_database(database)
    with Session(database) as db:
        assert db.scalars(select(User.role)).one() == "admin"
    database.dispose()


def test_inconsistent_migration_history_is_not_reset(monkeypatch):
    database = create_engine("sqlite://")
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "admin@example.org")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD_HASH", hash_password(secrets.token_urlsafe(24)))
    predeploy.prepare_database(database)
    with database.begin() as connection:
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        connection.execute(text("DROP TABLE users"))
    with pytest.raises(RuntimeError, match="Faltan tablas.*users"):
        predeploy.prepare_database(database)
    with database.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == revision
        assert not inspect(connection).has_table("users")
    database.dispose()
