import json
import secrets

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import predeploy, railway
from app.config import DEVELOPMENT_KEY, Settings
from app.database import Base
from app.main import health
from app.models import User
from app.security import verify_password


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
