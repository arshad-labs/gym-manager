from datetime import timedelta
from decimal import Decimal

from app.models import Member, Membership, Payment, Plan, db
from app.utils import ist_today


def test_add_member_partial_payment_collect_rest_and_renew(app, auth_client):
    with app.app_context():
        monthly = Plan.query.filter_by(name="Monthly").first()
        quarterly = Plan.query.filter_by(name="Quarterly").first()
        today = ist_today()

    # 1. Add member with partial payment (600 out of 1000)
    res = auth_client.post(
        "/members/add",
        data={
            "name": "Karan Mehta",
            "phone": "9811122233",
            "joining_date": today.isoformat(),
            "plan_id": str(monthly.id),
            "start_date": today.isoformat(),
            "discount": "0",
            "amount_paid": "600",
            "method": "cash",
        },
        follow_redirects=False,
    )
    assert res.status_code == 302

    with app.app_context():
        member = Member.query.filter_by(phone="9811122233").first()
        assert member is not None
        assert member.total_due == Decimal("400.00")
        ms = member.current_membership(today)
        assert ms.price == Decimal("1000.00")
        assert ms.balance_due == Decimal("400.00")
        member_id = member.id
        ms_id = ms.id

    # 2. Prevent overpayment (negative balance)
    res_over = auth_client.post(
        f"/members/{member_id}/pay",
        data={
            "membership_id": str(ms_id),
            "amount": "500",
            "payment_date": today.isoformat(),
            "method": "upi",
        },
    )
    assert res_over.status_code == 400

    # 3. Collect remaining 400
    res_pay = auth_client.post(
        f"/members/{member_id}/pay",
        data={
            "membership_id": str(ms_id),
            "amount": "400",
            "payment_date": today.isoformat(),
            "method": "upi",
        },
        follow_redirects=False,
    )
    assert res_pay.status_code == 302

    with app.app_context():
        member = db.session.get(Member, member_id)
        assert member.total_due == Decimal("0.00")

    # 4. Changing plan price must NOT affect old memberships
    auth_client.post(
        "/settings/plans",
        data={
            "plan_id": str(monthly.id),
            "name": "Monthly",
            "duration_months": "1",
            "price": "1500",
            "is_active": "1",
        },
    )
    with app.app_context():
        old_ms = db.session.get(Membership, ms_id)
        assert old_ms.price == Decimal("1000.00")
        assert old_ms.balance_due == Decimal("0.00")

    # 5. Renew membership (starts day after current end_date)
    with app.app_context():
        expected_start = old_ms.end_date + timedelta(days=1)

    res_renew = auth_client.post(
        f"/members/{member_id}/renew",
        data={
            "plan_id": str(quarterly.id),
            "start_date": expected_start.isoformat(),
            "discount": "200",
            "amount_paid": "2500",
            "method": "upi",
        },
        follow_redirects=False,
    )
    assert res_renew.status_code == 302

    with app.app_context():
        member = db.session.get(Member, member_id)
        assert len(member.memberships) == 2
        assert member.total_due == Decimal("0.00")


def test_duplicate_phone_rejected_and_atomic(app, auth_client):
    with app.app_context():
        monthly = Plan.query.filter_by(name="Monthly").first()
        today = ist_today()

    auth_client.post(
        "/members/add",
        data={
            "name": "First User",
            "phone": "9900011122",
            "joining_date": today.isoformat(),
            "plan_id": str(monthly.id),
            "start_date": today.isoformat(),
            "discount": "0",
            "amount_paid": "1000",
            "method": "cash",
        },
    )

    res_dup = auth_client.post(
        "/members/add",
        data={
            "name": "Second User",
            "phone": "9900011122",
            "joining_date": today.isoformat(),
            "plan_id": str(monthly.id),
            "start_date": today.isoformat(),
            "discount": "0",
            "amount_paid": "1000",
            "method": "cash",
        },
    )
    assert res_dup.status_code == 400
    with app.app_context():
        assert Member.query.filter_by(phone="9900011122").count() == 1
        assert Member.query.count() == 1


def test_cancel_payment_keeps_history_and_restores_due(app, auth_client):
    with app.app_context():
        monthly = Plan.query.filter_by(name="Monthly").first()
        today = ist_today()

    auth_client.post(
        "/members/add",
        data={
            "name": "Sita Ram",
            "phone": "9777788888",
            "joining_date": today.isoformat(),
            "plan_id": str(monthly.id),
            "start_date": today.isoformat(),
            "discount": "0",
            "amount_paid": "1000",
            "method": "cash",
        },
    )
    with app.app_context():
        p = Payment.query.first()
        p_id = p.id
        m_id = p.membership.member_id

    res = auth_client.post(
        f"/payments/{p_id}/cancel",
        data={"cancel_reason": "Wrong entry"},
        follow_redirects=False,
    )
    assert res.status_code == 302

    with app.app_context():
        p = db.session.get(Payment, p_id)
        assert p is not None
        assert p.is_cancelled is True
        assert p.cancel_reason == "Wrong entry"
        member = db.session.get(Member, m_id)
        assert member.total_due == Decimal("1000.00")


def test_excel_export(auth_client):
    res = auth_client.get("/reports/export.xlsx")
    assert res.status_code == 200
    assert "spreadsheetml" in res.content_type
