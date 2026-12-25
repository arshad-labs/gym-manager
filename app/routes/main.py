from decimal import Decimal

from flask import Blueprint, Response, abort, render_template

from app.models import GymSettings, Member, Payment
from app.utils import ist_today

main_bp = Blueprint("main", __name__)


@main_bp.route("/health")
def health():
    """Health check endpoint that does not touch the database."""
    return Response("OK", status=200, mimetype="text/plain")


@main_bp.route("/")
def dashboard():
    today = ist_today()
    members = Member.query.filter_by(is_archived=False).all()

    active_count = 0
    expiring_count = 0
    expired_count = 0
    total_dues = Decimal("0.00")

    for m in members:
        st = m.status(today=today)
        if st in ("Active", "Expiring"):
            active_count += 1
        if st == "Expiring":
            expiring_count += 1
        elif st == "Expired":
            expired_count += 1
        total_dues += m.total_due

    month_start = today.replace(day=1)
    month_payments = Payment.query.filter(
        Payment.is_cancelled.is_(False),
        Payment.payment_date >= month_start,
        Payment.payment_date <= today,
    ).all()
    month_collection = sum((Decimal(p.amount) for p in month_payments), Decimal("0.00"))

    todays_payments = (
        Payment.query.filter(Payment.payment_date == today)
        .order_by(Payment.id.desc())
        .all()
    )

    return render_template(
        "dashboard.html",
        active_count=active_count,
        expiring_count=expiring_count,
        expired_count=expired_count,
        total_dues=total_dues,
        month_collection=month_collection,
        todays_payments=todays_payments,
    )


@main_bp.route("/media/logo")
def gym_logo():
    gym = GymSettings.get_solo()
    if not gym.logo_data:
        abort(404)
    return Response(gym.logo_data, mimetype=gym.logo_mime or "image/png")


@main_bp.route("/media/member/<int:member_id>")
def member_photo(member_id: int):
    member = Member.query.get_or_404(member_id)
    if not member.photo_data:
        abort(404)
    return Response(member.photo_data, mimetype=member.photo_mime or "image/jpeg")
