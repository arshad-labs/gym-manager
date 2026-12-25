from datetime import datetime, timezone
from decimal import Decimal

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

from app.utils import ist_today

db = SQLAlchemy()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Owner(db.Model):
    __tablename__ = "owners"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, default="owner")
    password_hash = db.Column(db.String(255), nullable=False)
    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def is_locked(self, now: datetime | None = None) -> bool:
        if not self.locked_until:
            return False
        now = now or utc_now()
        locked_until = self.locked_until
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        return now < locked_until


class GymSettings(db.Model):
    __tablename__ = "gym_settings"

    id = db.Column(db.Integer, primary_key=True)
    gym_name = db.Column(db.String(120), nullable=False, default="IronPulse Fitness")
    address = db.Column(db.Text, nullable=False, default="")
    phone = db.Column(db.String(20), nullable=False, default="")
    logo_data = db.Column(db.LargeBinary, nullable=True)
    logo_mime = db.Column(db.String(50), nullable=True)

    wa_template_welcome = db.Column(
        db.Text,
        nullable=False,
        default=(
            "Hi {name}, welcome to {gym_name}! Your {plan} membership is active "
            "until {end_date}. Thank you!"
        ),
    )
    wa_template_expiring = db.Column(
        db.Text,
        nullable=False,
        default=(
            "Hi {name}, your {plan} membership at {gym_name} expires on {end_date}. "
            "Please renew soon to continue your workouts."
        ),
    )
    wa_template_expired = db.Column(
        db.Text,
        nullable=False,
        default=(
            "Hi {name}, your {plan} membership at {gym_name} expired on {end_date}. "
            "Renew today to get back on track!"
        ),
    )
    wa_template_dues = db.Column(
        db.Text,
        nullable=False,
        default=(
            "Hi {name}, friendly reminder from {gym_name} that your pending "
            "balance is {amount} for your {plan} plan. Thank you!"
        ),
    )

    @classmethod
    def get_solo(cls) -> "GymSettings":
        settings = db.session.get(cls, 1)
        if settings is None:
            settings = cls(id=1)
            db.session.add(settings)
            db.session.commit()
        return settings


class Plan(db.Model):
    __tablename__ = "plans"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    duration_months = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    memberships = db.relationship("Membership", back_populates="plan", lazy="dynamic")

    @classmethod
    def seed_defaults(cls) -> None:
        if cls.query.count() > 0:
            return
        defaults = [
            cls(name="Monthly", duration_months=1, price=Decimal("1000.00"), sort_order=1),
            cls(name="Quarterly", duration_months=3, price=Decimal("2700.00"), sort_order=2),
            cls(name="Half-yearly", duration_months=6, price=Decimal("5000.00"), sort_order=3),
            cls(name="Yearly", duration_months=12, price=Decimal("9000.00"), sort_order=4),
        ]
        db.session.add_all(defaults)
        db.session.commit()


class Member(db.Model):
    __tablename__ = "members"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    phone = db.Column(db.String(10), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), nullable=True)
    gender = db.Column(db.String(20), nullable=True)
    date_of_birth = db.Column(db.Date, nullable=True)
    address = db.Column(db.Text, nullable=True)
    photo_data = db.Column(db.LargeBinary, nullable=True)
    photo_mime = db.Column(db.String(50), nullable=True)
    joining_date = db.Column(db.Date, nullable=False, default=ist_today)
    notes = db.Column(db.Text, nullable=True)
    is_archived = db.Column(db.Boolean, nullable=False, default=False, index=True)
    archived_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    memberships = db.relationship(
        "Membership",
        back_populates="member",
        order_by="Membership.start_date.desc(), Membership.id.desc()",
        cascade="all, delete-orphan",
    )

    def current_membership(self, today=None) -> "Membership | None":
        today = today or ist_today()
        all_ms = list(self.memberships)
        if not all_ms:
            return None

        active = [m for m in all_ms if m.start_date <= today <= m.end_date]
        if active:
            return max(active, key=lambda m: (m.end_date, m.id))

        upcoming = [m for m in all_ms if m.start_date > today]
        if upcoming:
            return min(upcoming, key=lambda m: (m.start_date, m.id))

        return max(all_ms, key=lambda m: (m.end_date, m.id))

    def status(self, today=None) -> str:
        today = today or ist_today()
        m = self.current_membership(today=today)
        if not m:
            return "Expired"
        return m.status(today=today)

    @property
    def total_due(self) -> Decimal:
        total = Decimal("0.00")
        for m in self.memberships:
            total += m.balance_due
        return total

    @property
    def initials(self) -> str:
        parts = [p[0].upper() for p in (self.name or "").split() if p]
        return "".join(parts[:2]) or "M"


class Membership(db.Model):
    __tablename__ = "memberships"

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(
        db.Integer, db.ForeignKey("members.id", ondelete="CASCADE"), nullable=False, index=True
    )
    plan_id = db.Column(db.Integer, db.ForeignKey("plans.id"), nullable=False)
    plan_name_snapshot = db.Column(db.String(80), nullable=False)
    start_date = db.Column(db.Date, nullable=False, index=True)
    end_date = db.Column(db.Date, nullable=False, index=True)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    discount = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    member = db.relationship("Member", back_populates="memberships")
    plan = db.relationship("Plan", back_populates="memberships")
    payments = db.relationship(
        "Payment",
        back_populates="membership",
        order_by="Payment.payment_date.desc(), Payment.id.desc()",
        cascade="all, delete-orphan",
    )

    @property
    def net_price(self) -> Decimal:
        val = Decimal(self.price) - Decimal(self.discount or 0)
        return max(Decimal("0.00"), val)

    @property
    def amount_paid(self) -> Decimal:
        total = Decimal("0.00")
        for p in self.payments:
            if not p.is_cancelled:
                total += Decimal(p.amount)
        return total

    @property
    def balance_due(self) -> Decimal:
        due = self.net_price - self.amount_paid
        return max(Decimal("0.00"), due)

    def status(self, today=None) -> str:
        today = today or ist_today()
        if today < self.start_date:
            return "Upcoming"
        if today > self.end_date:
            return "Expired"
        if (self.end_date - today).days <= 7:
            return "Expiring"
        return "Active"


class Payment(db.Model):
    __tablename__ = "payments"

    VALID_METHODS = ("cash", "upi", "card", "other")

    id = db.Column(db.Integer, primary_key=True)
    membership_id = db.Column(
        db.Integer, db.ForeignKey("memberships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    payment_date = db.Column(db.Date, nullable=False, default=ist_today, index=True)
    method = db.Column(db.String(20), nullable=False, default="cash")
    note = db.Column(db.String(255), nullable=True)
    receipt_number = db.Column(db.String(40), unique=True, nullable=False, index=True)
    is_cancelled = db.Column(db.Boolean, nullable=False, default=False)
    cancelled_at = db.Column(db.DateTime(timezone=True), nullable=True)
    cancel_reason = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now)

    membership = db.relationship("Membership", back_populates="payments")
