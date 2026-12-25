from datetime import datetime
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app.models import GymSettings, Member, Membership, Payment, Plan, db, utc_now
from app.utils import (
    build_whatsapp_url,
    calculate_end_date,
    default_renewal_start_date,
    format_date_indian,
    format_inr,
    generate_receipt_number,
    ist_today,
    parse_decimal,
)

memberships_bp = Blueprint("memberships", __name__)


def _parse_date(raw: str | None):
    if not raw or not raw.strip():
        return None
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


@memberships_bp.route("/members/<int:member_id>/renew", methods=["GET", "POST"])
def renew_membership(member_id: int):
    member = Member.query.get_or_404(member_id)
    today = ist_today()
    plans = (
        Plan.query.filter_by(is_active=True)
        .order_by(Plan.sort_order.asc(), Plan.duration_months.asc())
        .all()
    )
    current_ms = member.current_membership(today=today)
    suggested_start = default_renewal_start_date(
        current_ms.end_date if current_ms else None, today=today
    )

    default_plan = (
        current_ms.plan
        if current_ms and current_ms.plan and current_ms.plan.is_active
        else (plans[0] if plans else None)
    )

    form_data = {
        "plan_id": str(default_plan.id) if default_plan else "",
        "start_date": suggested_start.isoformat(),
        "discount": "0",
        "amount_paid": str(int(default_plan.price)) if default_plan else "0",
        "method": "upi",
        "note": "",
    }

    if request.method == "POST":
        for k in form_data:
            form_data[k] = (request.form.get(k) or "").strip()

        errors = []
        plan = (
            db.session.get(Plan, int(form_data["plan_id"]))
            if form_data["plan_id"].isdigit()
            else None
        )
        if not plan or not plan.is_active:
            errors.append("Please select an active plan.")

        start_date = _parse_date(form_data["start_date"])
        if not start_date:
            errors.append("Please enter a valid start date.")

        discount = parse_decimal(form_data["discount"], Decimal("0.00"))
        if discount is None or discount < 0:
            errors.append("Discount must be 0 or greater.")

        amount_paid = parse_decimal(form_data["amount_paid"], Decimal("0.00"))
        if amount_paid is None or amount_paid < 0:
            errors.append("Amount paid must be 0 or greater.")

        method = form_data["method"]
        if method not in Payment.VALID_METHODS:
            errors.append("Select a valid payment method.")

        if plan and discount is not None:
            if discount > Decimal(plan.price):
                errors.append("Discount cannot exceed plan price.")
            elif amount_paid is not None:
                net_price = Decimal(plan.price) - discount
                if amount_paid > net_price:
                    errors.append(
                        f"Amount paid ({format_inr(amount_paid)}) cannot exceed payable amount ({format_inr(net_price)})."
                    )

        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "memberships/renew.html",
                    member=member,
                    plans=plans,
                    current_ms=current_ms,
                    form_data=form_data,
                ),
                400,
            )

        end_date = calculate_end_date(start_date, plan.duration_months)
        ms = Membership(
            member_id=member.id,
            plan_id=plan.id,
            plan_name_snapshot=plan.name,
            start_date=start_date,
            end_date=end_date,
            price=plan.price,
            discount=discount,
        )
        db.session.add(ms)
        db.session.flush()

        payment = None
        if amount_paid > 0:
            payment = Payment(
                membership_id=ms.id,
                amount=amount_paid,
                payment_date=today,
                method=method,
                note=form_data["note"] or "Renewal payment",
                receipt_number=generate_receipt_number(today),
            )
            db.session.add(payment)

        db.session.commit()
        flash(f"Membership renewed for '{member.name}'.", "success")
        if payment:
            return redirect(url_for("memberships.receipt", payment_id=payment.id))
        return redirect(url_for("members.member_detail", member_id=member.id))

    return render_template(
        "memberships/renew.html",
        member=member,
        plans=plans,
        current_ms=current_ms,
        form_data=form_data,
    )


@memberships_bp.route("/members/<int:member_id>/pay", methods=["GET", "POST"])
def add_payment(member_id: int):
    member = Member.query.get_or_404(member_id)
    today = ist_today()
    due_memberships = [ms for ms in member.memberships if ms.balance_due > 0]

    if not due_memberships:
        flash("This member has no pending dues.", "info")
        return redirect(url_for("members.member_detail", member_id=member.id))

    selected_id = request.args.get("membership_id", type=int) or due_memberships[0].id
    selected_ms = next((m for m in due_memberships if m.id == selected_id), due_memberships[0])

    form_data = {
        "membership_id": str(selected_ms.id),
        "amount": str(selected_ms.balance_due),
        "payment_date": today.isoformat(),
        "method": "upi",
        "note": "",
    }

    if request.method == "POST":
        for k in form_data:
            form_data[k] = (request.form.get(k) or "").strip()

        errors = []
        ms = (
            Membership.query.filter_by(
                id=int(form_data["membership_id"]), member_id=member.id
            ).first()
            if form_data["membership_id"].isdigit()
            else None
        )
        if not ms:
            errors.append("Select a valid membership.")

        amount = parse_decimal(form_data["amount"])
        if amount is None or amount <= 0:
            errors.append("Payment amount must be greater than zero.")
        elif ms and amount > ms.balance_due:
            errors.append(
                f"Payment ({format_inr(amount)}) cannot exceed balance due ({format_inr(ms.balance_due)})."
            )

        payment_date = _parse_date(form_data["payment_date"])
        if not payment_date:
            errors.append("Enter a valid payment date.")

        method = form_data["method"]
        if method not in Payment.VALID_METHODS:
            errors.append("Select a valid payment method.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return (
                render_template(
                    "memberships/pay.html",
                    member=member,
                    due_memberships=due_memberships,
                    form_data=form_data,
                ),
                400,
            )

        payment = Payment(
            membership_id=ms.id,
            amount=amount,
            payment_date=payment_date,
            method=method,
            note=form_data["note"] or None,
            receipt_number=generate_receipt_number(payment_date),
        )
        db.session.add(payment)
        db.session.commit()
        flash("Payment recorded successfully.", "success")
        return redirect(url_for("memberships.receipt", payment_id=payment.id))

    return render_template(
        "memberships/pay.html",
        member=member,
        due_memberships=due_memberships,
        form_data=form_data,
    )


@memberships_bp.route("/payments/<int:payment_id>/cancel", methods=["POST"])
def cancel_payment(payment_id: int):
    payment = Payment.query.get_or_404(payment_id)
    member_id = payment.membership.member_id
    reason = (request.form.get("cancel_reason") or "").strip()

    if payment.is_cancelled:
        flash("This payment is already cancelled.", "info")
        return redirect(url_for("members.member_detail", member_id=member_id))

    if not reason:
        flash("Please enter a reason for cancelling the payment.", "danger")
        return redirect(url_for("members.member_detail", member_id=member_id))

    payment.is_cancelled = True
    payment.cancelled_at = utc_now()
    payment.cancel_reason = reason
    db.session.commit()
    flash(f"Payment {payment.receipt_number} cancelled and kept in history.", "info")
    return redirect(url_for("members.member_detail", member_id=member_id))


@memberships_bp.route("/receipts/<int:payment_id>")
def receipt(payment_id: int):
    payment = Payment.query.get_or_404(payment_id)
    membership = payment.membership
    member = membership.member
    gym = GymSettings.get_solo()

    wa_text = (
        f"*{gym.gym_name}* - Payment Receipt\n"
        f"Receipt No: {payment.receipt_number}\n"
        f"Member: {member.name}\n"
        f"Plan: {membership.plan_name_snapshot}\n"
        f"Period: {format_date_indian(membership.start_date)} to {format_date_indian(membership.end_date)}\n"
        f"Amount Paid: {format_inr(payment.amount)} ({payment.method.upper()})\n"
        f"Date: {format_date_indian(payment.payment_date)}\n"
        f"Balance Due: {format_inr(membership.balance_due)}\n"
        f"Thank you!"
    )
    wa_url = build_whatsapp_url(member.phone, wa_text)

    return render_template(
        "memberships/receipt.html",
        payment=payment,
        membership=membership,
        member=member,
        gym=gym,
        wa_url=wa_url,
    )
