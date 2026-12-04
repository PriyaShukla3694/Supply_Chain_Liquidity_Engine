import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.session import Base, get_db
from app.main import app
from app.models.user import User


def _valid_prod_kwargs() -> dict:
    return {
        "ENVIRONMENT": "production",
        "JWT_SECRET": "a-very-strong-production-secret-key-at-least-32-chars",
        "database_url": "postgresql://prod_user:strong_pw@db:5432/liquidity_engine",
        "CORS_ORIGINS": "https://app.example.com",
    }


def test_production_settings_valid():
    cfg = Settings(**_valid_prod_kwargs())
    assert cfg.ENVIRONMENT == "production"


def test_production_settings_rejects_default_or_short_jwt():
    bad_default = _valid_prod_kwargs()
    bad_default["JWT_SECRET"] = "supersecretjwtkeyforlocaldevelopmentonly12345"
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(**bad_default)

    bad_short = _valid_prod_kwargs()
    bad_short["JWT_SECRET"] = "too-short-secret"
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(**bad_short)


def test_production_settings_rejects_default_postgres_credentials():
    bad_db = _valid_prod_kwargs()
    bad_db["database_url"] = "postgresql://postgres:postgres@db:5432/liquidity_engine"
    with pytest.raises(ValueError, match="postgres:postgres"):
        Settings(**bad_db)


def test_production_settings_rejects_localhost_cors():
    bad_cors = _valid_prod_kwargs()
    bad_cors["CORS_ORIGINS"] = "https://app.example.com,http://localhost:5173"
    with pytest.raises(ValueError, match="localhost"):
        Settings(**bad_cors)


def test_register_zero_users_returns_403_in_production(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSession()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr("app.api.auth.settings.ENVIRONMENT", "production")

    try:
        client = TestClient(app)
        resp = client.post(
            "/register",
            json={
                "username": "first_user",
                "password": "password123",
                "email": "first@example.com",
            },
        )
        assert resp.status_code == 403
        assert db.query(User).count() == 0
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=engine)


def test_create_admin_script_idempotent(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    import scripts.create_admin as create_admin_mod

    monkeypatch.setattr(create_admin_mod, "SessionLocal", TestingSession)
    monkeypatch.setenv("ADMIN_USERNAME", "prod_admin")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongPass123!")

    try:
        assert create_admin_mod.create_initial_admin() == 0
        db = TestingSession()
        assert db.query(User).count() == 1
        admin = db.query(User).first()
        assert admin.username == "prod_admin"
        assert admin.role == "admin"
        db.close()

        # Re-running when users exist is a no-op returning 0
        assert create_admin_mod.create_initial_admin() == 0
        db2 = TestingSession()
        assert db2.query(User).count() == 1
        db2.close()
    finally:
        Base.metadata.drop_all(bind=engine)
