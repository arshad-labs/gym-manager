from app.models import Owner


def test_health_endpoint_is_public(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.data == b"OK"


def test_protected_routes_redirect_to_login(client):
    for path in ["/", "/members", "/members/add", "/reports", "/reports/export.xlsx", "/settings"]:
        res = client.get(path, follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]


def test_login_lockout_after_5_wrong_attempts(app, client):
    for _ in range(4):
        res = client.post("/login", data={"username": "owner", "password": "wrong"})
        assert res.status_code == 200

    # 5th failed attempt triggers 15-minute lockout
    res5 = client.post("/login", data={"username": "owner", "password": "wrong"})
    assert res5.status_code == 429

    # Even correct password is blocked while locked
    res_locked = client.post("/login", data={"username": "owner", "password": "secret123"})
    assert res_locked.status_code == 429

    with app.app_context():
        owner = Owner.query.filter_by(username="owner").first()
        assert owner.is_locked() is True


def test_dashboard_after_login(auth_client):
    res = auth_client.get("/")
    assert res.status_code == 200
    assert b"Dashboard" in res.data
