import io
from collections import defaultdict
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from flask import Blueprint, Response, render_template
from openpyxl import Workbook
from openpyxl.styles import Font

from app.models import Member, Membership, Payment
from app.utils import format_date_indian, ist_today

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


@reports_bp.route("")
def index():
    today = ist_today()
    months = []
    cur = today.replace(day=1)
    for _ in range(12):
        months.append(cur)
        cur = cur - relativedelta(months=1)
    months.reverse()

    month_keys = [(m.year, m.month) for m in months]
    collection_by_month = defaultdict(Decimal)
    new_members_by_month = defaultdict(int)
    expired_by_month = defaultdict(int)

    payments = Payment.query.filter(Payment.is_cancelled.is_(False)).all()
    method_totals_all = defaultdict(Decimal)
    method_totals_month = defaultdict(Decimal)

    for p in payments:
        amt = Decimal(p.amount)
        collection_by_month[(p.payment_date.year, p.payment_date.month)] += amt
        method_totals_all[p.method] += amt
        if p.payment_date.year == today.year and p.payment_date.month == today.month:
            method_totals_month[p.method] += amt

    for m in Member.query.filter_by(is_archived=False).all():
        new_members_by_month[(m.joining_date.year, m.joining_date.month)] += 1

    for ms in Membership.query.all():
        if ms.end_date < today:
            expired_by_month[(ms.end_date.year, ms.end_date.month)] += 1

    monthly_rows = []
    for m in reversed(months):
        key = (m.year, m.month)
        monthly_rows.append(
            {
                "label": m.strftime("%b %Y"),
                "collection": collection_by_month[key],
                "new_members": new_members_by_month[key],
                "expired": expired_by_month[key],
            }
        )

    methods = ["upi", "cash", "card", "other"]
    method_rows = [
        {
            "method": meth.upper() if meth == "upi" else meth.title(),
            "this_month": method_totals_month[meth],
            "all_time": method_totals_all[meth],
        }
        for meth in methods
    ]

    return render_template(
        "reports/index.html",
        monthly_rows=monthly_rows,
        method_rows=method_rows,
        current_month_label=today.strftime("%b %Y"),
    )


@reports_bp.route("/export.xlsx")
def export_excel():
    today = ist_today()
    wb = Workbook()

    # Sheet 1: Members
    ws_members = wb.active
    ws_members.title = "Members"
    headers_m = [
        "ID",
        "Name",
        "Phone",
        "Email",
        "Gender",
        "DOB",
        "Address",
        "Joining Date",
        "Status",
        "Total Due (INR)",
        "Archived",
        "Notes",
    ]
    ws_members.append(headers_m)
    for cell in ws_members[1]:
        cell.font = Font(bold=True)

    for m in Member.query.order_by(Member.id.asc()).all():
        ws_members.append(
            [
                m.id,
                m.name,
                m.phone,
                m.email or "",
                m.gender or "",
                format_date_indian(m.date_of_birth) if m.date_of_birth else "",
                m.address or "",
                format_date_indian(m.joining_date),
                "Archived" if m.is_archived else m.status(today),
                float(m.total_due),
                "Yes" if m.is_archived else "No",
                m.notes or "",
            ]
        )

    # Sheet 2: Memberships
    ws_ms = wb.create_sheet("Memberships")
    headers_ms = [
        "ID",
        "Member",
        "Phone",
        "Plan",
        "Start Date",
        "End Date",
        "Price (INR)",
        "Discount (INR)",
        "Paid (INR)",
        "Balance Due (INR)",
        "Status",
    ]
    ws_ms.append(headers_ms)
    for cell in ws_ms[1]:
        cell.font = Font(bold=True)

    for ms in Membership.query.order_by(Membership.id.desc()).all():
        ws_ms.append(
            [
                ms.id,
                ms.member.name,
                ms.member.phone,
                ms.plan_name_snapshot,
                format_date_indian(ms.start_date),
                format_date_indian(ms.end_date),
                float(ms.price),
                float(ms.discount),
                float(ms.amount_paid),
                float(ms.balance_due),
                ms.status(today),
            ]
        )

    # Sheet 3: Payments
    ws_pay = wb.create_sheet("Payments")
    headers_p = [
        "Receipt No",
        "Date",
        "Member",
        "Phone",
        "Plan",
        "Amount (INR)",
        "Method",
        "Note",
        "Status",
        "Cancel Reason",
    ]
    ws_pay.append(headers_p)
    for cell in ws_pay[1]:
        cell.font = Font(bold=True)

    for p in Payment.query.order_by(Payment.payment_date.desc(), Payment.id.desc()).all():
        ws_pay.append(
            [
                p.receipt_number,
                format_date_indian(p.payment_date),
                p.membership.member.name,
                p.membership.member.phone,
                p.membership.plan_name_snapshot,
                float(p.amount),
                p.method.upper(),
                p.note or "",
                "Cancelled" if p.is_cancelled else "Valid",
                p.cancel_reason or "",
            ]
        )

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"gym-report-{today.strftime('%Y-%m-%d')}.xlsx"
    return Response(
        buf.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
