from datetime import date, datetime
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.models import GymSettings, Member, Membership, Payment, Plan, db, utc_now
from app.utils import (
    build_whatsapp_url,
    calculate_end_date,
    format_date_indian,
    format_inr,
    generate_receipt_number,
    ist_today,
    parse_decimal,
    process_uploaded_image,
    render_wa_template,
    validate_phone,
)

members_bp = Blueprint("members", __name__, url_prefix="/members")
PER_PAGE = 20


def _parse_date(raw: str | None, default: date | None = None) -> date | None:
    if not raw or not raw.strip():
        return default
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


@members_bp.route("")
def list_members():
    today = ist_today()
    q = (request.args.get("q") or "").strip()
    status_filter = (request.args.get("status") or "all").strip().lower()
    dues_only = request.args.get("dues") == "1"
    sort_by = (request.args.get("sort") or "recent").strip().lower()
    page = max(1, request.args.get("page", 1, type=int))

    query = Member.query
    if status_filter == "archived":
        query = query.filter(Member.is_archived.is_(True))
    else:
        query = query.filter(Member.is_archived.is_(False))

    if q:
        like_pattern = f"%{q}%"
        query = query.filter(
            db.or_(Member.name.ilike(like_pattern), Member.phone.ilike(like_pattern))
        )

    all_matching = query.all()

    filtered = []
    for m in all_matching:
        st = m.status(today=today)
        due = m.total_due

        if status_filter == "active" and st not in ("Active", "Expiring"):
            continue
        elif status_filter == "expiring" and st != "Expiring":
            continue
        elif status_filter == "expired" and st != "Expired":
            continue
        elif status_filter == "upcoming" and st != "Upcoming":
            continue

        if dues_only and due <= 0:
            continue

        filtered.append(m)

    if sort_by == "name":
        filtered.sort(key=lambda m: (m.name or "").lower())
    elif sort_by == "end_date":
        filtered.sort(
            key=lambda m: (
                m.current_membership(today).end_date
                if m.current_membership(today)
                else date.max
            )
        )
    elif sort_by == "due":
        filtered.sort(key=lambda m: m.total_due, reverse=True)
    else:  # recent
        filtered.sort(key=lambda m: m.id, reverse=True)

    total = len(filtered)
    total_pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = min(page, total_pages)
    start_idx = (page - 1) * PER_PAGE
    items = filtered[start_idx : start_idx + PER_PAGE]

    return render_template(
        "members/list.html",
        members=items,
        total=total,
        page=page,
        total_pages=total_pages,
        q=q,
        status_filter=status_filter,
        dues_only=dues_only,
        sort_by=sort_by,
    )


@members_bp.route("/add", methods=["GET", "POST"])
def add_member():
    today = ist_today()
    plans = (
        Plan.query.filter_by(is_active=True)
        .order_by(Plan.sort_order.asc(), Plan.duration_months.asc())
        .all()
    )

    form_data = {
        "name": "",
        "phone": "",
        "email": "",
        "gender": "",
        "date_of_birth": "",
        "address": "",
        "joining_date": today.isoformat(),
        "notes": "",
        "plan_id": str(plans[0].id) if plans else "",
        "start_date": today.isoformat(),
        "discount": "0",
        "amount_paid": str(int(plans[0].price)) if plans else "0",
        "method": "cash",
        "payment_note": "",
    }

    if request.method == "POST":
        for k in form_data:
            if k in request.form:
                form_data[k] = request.form.get(k, "").strip()

        errors = []
        name = form_data["name"]
        if not name:
            errors.append("Member name is required.")

        phone = validate_phone(form_data["phone"])
        if not phone:
            errors.append("Enter a valid 10-digit Indian phone number.")
        else:
            existing = Member.query.filter_by(phone=phone).first()
            if existing:
                if existing.is_archived:
                    errors.append(
                        f"Phone {phone} belongs to archived member '{existing.name}'. Restore them instead."
                    )
                else:
                    errors.append(f"Phone {phone} is already registered to '{existing.name}'.")

        joining_date = _parse_date(form_data["joining_date"], today)
        if not joining_date:
            errors.append("Enter a valid joining date.")

        dob = None
        if form_data["date_of_birth"]:
            dob = _parse_date(form_data["date_of_birth"])
            if not dob:
                errors.append("Enter a valid date of birth.")

        plan = db.session.get(Plan, int(form_data["plan_id"])) if form_data["plan_id"].isdigit() else None
        if not plan or not plan.is_active:
            errors.append("Please select an active membership plan.")

        start_date = _parse_date(form_data["start_date"], today)
        if not start_date:
            errors.append("Enter a valid membership start date.")

        discount = parse_decimal(form_data["discount"], Decimal("0.00"))
        if discount is None or discount < 0:
            errors.append("Discount must be 0 or greater.")

        amount_paid = parse_decimal(form_data["amount_paid"], Decimal("0.00"))
        if amount_paid is None or amount_paid < 0:
            errors.append("Amount paid must be 0 or greater.")

        method = form_data["method"]
        if method not in Payment.VALID_METHODS:
            errors.append("Select a valid payment method.")

        if plan and discount is not None and discount > Decimal(plan.price):
            errors.append("Discount cannot exceed the plan price.")

        if plan and discount is not None and amount_paid is not None:
            net_price = Decimal(plan.price) - discount
            if amount_paid > net_price:
                errors.append(
                    f"Amount paid ({format_inr(amount_paid)}) cannot exceed payable amount ({format_inr(net_price)})."
                )

        photo_data = None
        photo_mime = None
        photo_file = request.files.get("photo")
        if photo_file and photo_file.filename:
            try:
                photo_data, photo_mime = process_uploaded_image(photo_file)
            except ValueError as exc:
                errors.append(str(exc))

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("members/add.html", plans=plans, form_data=form_data), 400

        # Atomic save: Member + Membership + optional initial Payment
        try:
            member = Member(
                name=name,
                phone=phone,
                email=form_data["email"] or None,
                gender=form_data["gender"] or None,
                date_of_birth=dob,
                address=form_data["address"] or None,
                photo_data=photo_data,
                photo_mime=photo_mime,
                joining_date=joining_date,
                notes=form_data["notes"] or None,
            )
            db.session.add(member)
            db.session.flush()

            end_date = calculate_end_date(start_date, plan.duration_months)
            membership = Membership(
                member_id=member.id,
                plan_id=plan.id,
                plan_name_snapshot=plan.name,
                start_date=start_date,
                end_date=end_date,
                price=plan.price,
                discount=discount,
            )
            db.session.add(membership)
            db.session.flush()

            payment = None
            if amount_paid > 0:
                payment = Payment(
                    membership_id=membership.id,
                    amount=amount_paid,
                    payment_date=today,
                    method=method,
                    note=form_data["payment_note"] or "Initial payment",
                    receipt_number=generate_receipt_number(today),
                )
                db.session.add(payment)

            db.session.commit()
        except Exception:
            db.session.rollback()
            flash("Could not save member due to an unexpected error. Nothing was saved.", "danger")
            return render_template("members/add.html", plans=plans, form_data=form_data), 500

        flash(f"Member '{member.name}' added successfully.", "success")
        if payment:
            return redirect(url_for("memberships.receipt", payment_id=payment.id))
        return redirect(url_for("members.member_detail", member_id=member.id))

    return render_template("members/add.html", plans=plans, form_data=form_data)


@members_bp.route("/<int:member_id>")
def member_detail(member_id: int):
    member = Member.query.get_or_404(member_id)
    today = ist_today()
    gym = GymSettings.get_solo()
    current_ms = member.current_membership(today=today)
    status = member.status(today=today)
    total_due = member.total_due

    plan_name = current_ms.plan_name_snapshot if current_ms else "Gym"
    end_date_str = format_date_indian(current_ms.end_date) if current_ms else ""
    due_str = format_inr(total_due)

    wa_links = {
        "welcome": build_whatsapp_url(
            member.phone,
            render_wa_template(
                gym.wa_template_welcome,
                name=member.name,
                plan=plan_name,
                end_date=end_date_str,
                amount=due_str,
                gym_name=gym.gym_name,
            ),
        ),
        "expiring": build_whatsapp_url(
            member.phone,
            render_wa_template(
                gym.wa_template_expiring,
                name=member.name,
                plan=plan_name,
                end_date=end_date_str,
                amount=due_str,
                gym_name=gym.gym_name,
            ),
        ),
        "expired": build_whatsapp_url(
            member.phone,
            render_wa_template(
                gym.wa_template_expired,
                name=member.name,
                plan=plan_name,
                end_date=end_date_str,
                amount=due_str,
                gym_name=gym.gym_name,
            ),
        ),
        "dues": build_whatsapp_url(
            member.phone,
            render_wa_template(
                gym.wa_template_dues,
                name=member.name,
                plan=plan_name,
                end_date=end_date_str,
                amount=due_str,
                gym_name=gym.gym_name,
            ),
        ),
    }

    # Choose default WhatsApp action based on status/dues
    if total_due > 0:
        primary_wa_key = "dues"
    elif status == "Expiring":
        primary_wa_key = "expiring"
    elif status == "Expired":
        primary_wa_key = "expired"
    else:
        primary_wa_key = "welcome"

    all_payments = []
    for ms in member.memberships:
        for p in ms.payments:
            all_payments.append((p, ms))
    all_payments.sort(key=lambda item: (item[0].payment_date, item[0].id), reverse=True)

    return render_template(
        "members/detail.html",
        member=member,
        current_ms=current_ms,
        status=status,
        total_due=total_due,
        all_payments=all_payments,
        wa_links=wa_links,
        primary_wa_key=primary_wa_key,
    )


@members_bp.route("/<int:member_id>/edit", methods=["GET", "POST"])
def edit_member(member_id: int):
    member = Member.query.get_or_404(member_id)
    form_data = {
        "name": member.name,
        "phone": member.phone,
        "email": member.email or "",
        "gender": member.gender or "",
        "date_of_birth": member.date_of_birth.isoformat() if member.date_of_birth else "",
        "address": member.address or "",
        "joining_date": member.joining_date.isoformat(),
        "notes": member.notes or "",
    }

    if request.method == "POST":
        for k in form_data:
            form_data[k] = (request.form.get(k) or "").strip()

        errors = []
        if not form_data["name"]:
            errors.append("Member name is required.")

        phone = validate_phone(form_data["phone"])
        if not phone:
            errors.append("Enter a valid 10-digit Indian phone number.")
        else:
            existing = Member.query.filter(Member.phone == phone, Member.id != member.id).first()
            if existing:
                errors.append(f"Phone {phone} is already used by '{existing.name}'.")

        joining_date = _parse_date(form_data["joining_date"], member.joining_date)
        if not joining_date:
            errors.append("Enter a valid joining date.")

        dob = None
        if form_data["date_of_birth"]:
            dob = _parse_date(form_data["date_of_birth"])
            if not dob:
                errors.append("Enter a valid date of birth.")

        photo_file = request.files.get("photo")
        new_photo = None
        if photo_file and photo_file.filename:
            try:
                new_photo = process_uploaded_image(photo_file)
            except ValueError as exc:
                errors.append(str(exc))

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("members/edit.html", member=member, form_data=form_data), 400

        member.name = form_data["name"]
        member.phone = phone
        member.email = form_data["email"] or None
        member.gender = form_data["gender"] or None
        member.date_of_birth = dob
        member.address = form_data["address"] or None
        member.joining_date = joining_date
        member.notes = form_data["notes"] or None

        if request.form.get("remove_photo") == "1":
            member.photo_data = None
            member.photo_mime = None
        elif new_photo:
            member.photo_data, member.photo_mime = new_photo

        db.session.commit()
        flash("Member details updated.", "success")
        return redirect(url_for("members.member_detail", member_id=member.id))

    return render_template("members/edit.html", member=member, form_data=form_data)


@members_bp.route("/<int:member_id>/archive", methods=["POST"])
def archive_member(member_id: int):
    member = Member.query.get_or_404(member_id)
    member.is_archived = True
    member.archived_at = utc_now()
    db.session.commit()
    flash(f"'{member.name}' has been archived.", "info")
    return redirect(url_for("members.list_members"))


@members_bp.route("/<int:member_id>/restore", methods=["POST"])
def restore_member(member_id: int):
    member = Member.query.get_or_404(member_id)
    member.is_archived = False
    member.archived_at = None
    db.session.commit()
    flash(f"'{member.name}' has been restored.", "success")
    return redirect(url_for("members.member_detail", member_id=member.id))
