from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from app.models import GymSettings, Owner, Plan, db
from app.utils import parse_decimal, process_uploaded_image

settings_bp = Blueprint("settings", __name__, url_prefix="/settings")


@settings_bp.route("", methods=["GET"])
def index():
    gym = GymSettings.get_solo()
    plans = Plan.query.order_by(Plan.sort_order.asc(), Plan.duration_months.asc()).all()
    return render_template("settings/index.html", gym=gym, plans=plans)


@settings_bp.route("/gym", methods=["POST"])
def update_gym():
    gym = GymSettings.get_solo()
    gym_name = (request.form.get("gym_name") or "").strip()
    if not gym_name:
        flash("Gym name is required.", "danger")
        return redirect(url_for("settings.index"))

    gym.gym_name = gym_name
    gym.address = (request.form.get("address") or "").strip()
    gym.phone = (request.form.get("phone") or "").strip()

    if request.form.get("remove_logo") == "1":
        gym.logo_data = None
        gym.logo_mime = None
    else:
        logo_file = request.files.get("logo")
        if logo_file and logo_file.filename:
            try:
                gym.logo_data, gym.logo_mime = process_uploaded_image(logo_file)
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("settings.index"))

    db.session.commit()
    flash("Gym details updated.", "success")
    return redirect(url_for("settings.index"))


@settings_bp.route("/plans", methods=["POST"])
def save_plan():
    plan_id = request.form.get("plan_id", type=int)
    name = (request.form.get("name") or "").strip()
    months = request.form.get("duration_months", type=int)
    price = parse_decimal(request.form.get("price"))
    is_active = request.form.get("is_active") == "1"

    if not name or not months or months < 1 or price is None or price < 0:
        flash("Provide a valid plan name, duration (months >= 1), and price.", "danger")
        return redirect(url_for("settings.index") + "#plans")

    if plan_id:
        plan = Plan.query.get_or_404(plan_id)
        dup = Plan.query.filter(Plan.name == name, Plan.id != plan.id).first()
        if dup:
            flash(f"A plan named '{name}' already exists.", "danger")
            return redirect(url_for("settings.index") + "#plans")
        plan.name = name
        plan.duration_months = months
        plan.price = price
        plan.is_active = is_active
        db.session.commit()
        flash(f"Plan '{plan.name}' updated.", "success")
    else:
        if Plan.query.filter_by(name=name).first():
            flash(f"A plan named '{name}' already exists.", "danger")
            return redirect(url_for("settings.index") + "#plans")
        plan = Plan(
            name=name,
            duration_months=months,
            price=price,
            is_active=True,
            sort_order=Plan.query.count() + 1,
        )
        db.session.add(plan)
        db.session.commit()
        flash(f"Plan '{plan.name}' added.", "success")

    return redirect(url_for("settings.index") + "#plans")


@settings_bp.route("/whatsapp", methods=["POST"])
def update_whatsapp():
    gym = GymSettings.get_solo()
    gym.wa_template_welcome = (request.form.get("wa_template_welcome") or "").strip() or gym.wa_template_welcome
    gym.wa_template_expiring = (request.form.get("wa_template_expiring") or "").strip() or gym.wa_template_expiring
    gym.wa_template_expired = (request.form.get("wa_template_expired") or "").strip() or gym.wa_template_expired
    gym.wa_template_dues = (request.form.get("wa_template_dues") or "").strip() or gym.wa_template_dues
    db.session.commit()
    flash("WhatsApp templates saved.", "success")
    return redirect(url_for("settings.index") + "#whatsapp")


@settings_bp.route("/password", methods=["POST"])
def change_password():
    owner = db.session.get(Owner, session.get("owner_id"))
    current_pw = request.form.get("current_password") or ""
    new_pw = request.form.get("new_password") or ""
    confirm_pw = request.form.get("confirm_password") or ""

    if not owner or not owner.check_password(current_pw):
        flash("Current password is incorrect.", "danger")
        return redirect(url_for("settings.index") + "#password")

    if len(new_pw) < 6:
        flash("New password must be at least 6 characters.", "danger")
        return redirect(url_for("settings.index") + "#password")

    if new_pw != confirm_pw:
        flash("New passwords do not match.", "danger")
        return redirect(url_for("settings.index") + "#password")

    owner.set_password(new_pw)
    db.session.commit()
    flash("Password changed successfully.", "success")
    return redirect(url_for("settings.index") + "#password")
