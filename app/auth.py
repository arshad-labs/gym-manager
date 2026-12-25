from datetime import timedelta
from functools import wraps

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.models import GymSettings, Owner, db, utc_now

auth_bp = Blueprint("auth", __name__)

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("owner_id"):
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*args, **kwargs)

    return wrapped


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("owner_id"):
        return redirect(url_for("main.dashboard"))

    gym = GymSettings.get_solo()
    username_val = ""

    if request.method == "POST":
        username_val = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        remember = request.form.get("remember") == "1"

        owner = Owner.query.filter_by(username=username_val).first()
        now = utc_now()

        if owner and owner.is_locked(now):
            locked_until = owner.locked_until
            if locked_until.tzinfo is None:
                from datetime import timezone
                locked_until = locked_until.replace(tzinfo=timezone.utc)
            mins_left = max(1, int((locked_until - now).total_seconds() // 60) + 1)
            flash(
                f"Too many wrong attempts. Login is locked for {mins_left} more minute(s).",
                "danger",
            )
            return render_template("auth/login.html", gym=gym, username=username_val), 429

        if owner and owner.check_password(password):
            owner.failed_attempts = 0
            owner.locked_until = None
            db.session.commit()

            session.clear()
            session["owner_id"] = owner.id
            session.permanent = remember

            next_url = request.args.get("next") or ""
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("main.dashboard"))

        if owner:
            owner.failed_attempts += 1
            if owner.failed_attempts >= MAX_FAILED_ATTEMPTS:
                owner.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                owner.failed_attempts = 0
                db.session.commit()
                flash(
                    f"Too many wrong attempts. Login is locked for {LOCKOUT_MINUTES} minutes.",
                    "danger",
                )
                return render_template("auth/login.html", gym=gym, username=username_val), 429
            db.session.commit()

        flash("Invalid username or password.", "danger")

    return render_template("auth/login.html", gym=gym, username=username_val)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
