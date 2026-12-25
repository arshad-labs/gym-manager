import pytest

from app import create_app
from app.config import TestConfig
from app.models import GymSettings, Owner, Plan, db


@pytest.fixture
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        Plan.seed_defaults()
        GymSettings.get_solo()
        owner = Owner(username="owner")
        owner.set_password("secret123")
        db.session.add(owner)
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_client(client):
    res = client.post(
        "/login",
        data={"username": "owner", "password": "secret123", "remember": "1"},
        follow_redirects=False,
    )
    assert res.status_code == 302
    return client
