from datetime import timedelta
from decimal import Decimal

import click
from flask import current_app

from app.models import GymSettings, Member, Membership, Owner, Payment, Plan, db
from app.utils import calculate_end_date, generate_receipt_number, ist_today


def register_cli(app):
    @app.cli.command("create-owner")
    @click.option("--username", prompt=True, default="owner", help="Owner username.")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Owner password.",
    )
    def create_owner(username: str, password: str):
        """Create the single gym owner account."""
        if Owner.query.first() is not None:
            click.echo("An owner account already exists. Use 'flask reset-password' instead.")
            raise SystemExit(1)
        username = username.strip()
        if not username or len(password) < 6:
            click.echo("Username is required and password must be at least 6 characters.")
            raise SystemExit(1)

        owner = Owner(username=username)
        owner.set_password(password)
        db.session.add(owner)
        Plan.seed_defaults()
        GymSettings.get_solo()
        db.session.commit()
        click.echo(f"Owner account '{username}' created successfully.")

    @app.cli.command("reset-password")
    @click.option("--username", prompt=True, default="owner", help="Owner username.")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="New password.",
    )
    def reset_password(username: str, password: str):
        """Reset the owner's password and clear any login lockout."""
        owner = Owner.query.filter_by(username=username.strip()).first()
        if not owner:
            click.echo(f"Owner '{username}' not found.")
            raise SystemExit(1)
        if len(password) < 6:
            click.echo("Password must be at least 6 characters.")
            raise SystemExit(1)

        owner.set_password(password)
        owner.failed_attempts = 0
        owner.locked_until = None
        db.session.commit()
        click.echo(f"Password reset for '{owner.username}'.")

    @app.cli.command("seed-demo")
    @click.option("--yes", is_flag=True, help="Skip confirmation prompt.")
    def seed_demo(yes: bool):
        """Load clearly fake sample data for local testing only."""
        if not yes:
            click.confirm(
                "This loads fake demo members and payments for local testing. Continue?",
                abort=True,
            )

        Plan.seed_defaults()
        GymSettings.get_solo()
        plans = {p.name: p for p in Plan.query.all()}
        today = ist_today()

        demo_specs = [
            {
                "name": "Aarav Sharma (Demo)",
                "phone": "9800000001",
                "gender": "Male",
                "joining_date": today - timedelta(days=45),
                "plan": plans["Quarterly"],
                "start_date": today - timedelta(days=45),
                "paid": Decimal("2700.00"),
                "method": "upi",
            },
            {
                "name": "Priya Nair (Demo)",
                "phone": "9800000002",
                "gender": "Female",
                "joining_date": today - timedelta(days=27),
                "plan": plans["Monthly"],
                "start_date": today - timedelta(days=27),
                "paid": Decimal("600.00"),
                "method": "cash",
            },
            {
                "name": "Rohan Verma (Demo)",
                "phone": "9800000003",
                "gender": "Male",
                "joining_date": today - timedelta(days=100),
                "plan": plans["Monthly"],
                "start_date": today - timedelta(days=40),
                "paid": Decimal("1000.00"),
                "method": "card",
            },
            {
                "name": "Sneha Patil (Demo)",
                "phone": "9800000004",
                "gender": "Female",
                "joining_date": today - timedelta(days=5),
                "plan": plans["Half-yearly"],
                "start_date": today - timedelta(days=5),
                "paid": Decimal("3500.00"),
                "method": "upi",
            },
            {
                "name": "Vikram Singh (Demo)",
                "phone": "9800000005",
                "gender": "Male",
                "joining_date": today,
                "plan": plans["Yearly"],
                "start_date": today + timedelta(days=2),
                "paid": Decimal("9000.00"),
                "method": "upi",
            },
        ]

        added = 0
        for spec in demo_specs:
            if Member.query.filter_by(phone=spec["phone"]).first():
                continue
            plan = spec["plan"]
            start = spec["start_date"]
            end = calculate_end_date(start, plan.duration_months)
            member = Member(
                name=spec["name"],
                phone=spec["phone"],
                gender=spec["gender"],
                joining_date=spec["joining_date"],
                notes="Demo record for local testing",
            )
            db.session.add(member)
            db.session.flush()

            ms = Membership(
                member_id=member.id,
                plan_id=plan.id,
                plan_name_snapshot=plan.name,
                start_date=start,
                end_date=end,
                price=plan.price,
                discount=Decimal("0.00"),
            )
            db.session.add(ms)
            db.session.flush()

            if spec["paid"] > 0:
                payment = Payment(
                    membership_id=ms.id,
                    amount=spec["paid"],
                    payment_date=start if start <= today else today,
                    method=spec["method"],
                    note="Demo initial payment",
                    receipt_number=generate_receipt_number(today),
                )
                db.session.add(payment)
            added += 1

        db.session.commit()
        click.echo(f"Seeded {added} demo member(s).")
