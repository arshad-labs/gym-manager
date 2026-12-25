# Gym Manager

A mobile-first, production-ready web app for a single small gym in India. Built for a non-technical gym owner who mostly uses a phone.

## Features

- **Owner-only login**: Single owner account created via CLI, 5-attempt 15-minute lockout, CSRF protection, secure cookies, and 30-day "Keep me logged in".
- **Dashboard**: Active members, expiring in 7 days, expired, total dues, this month's collection, today's payments, and a large **Add Member** button.
- **Members**: Instant search by name or phone, status filters (`Active`, `Expiring`, `Expired`, `Upcoming`, `Archived`), dues filter, sorting, and pagination.
- **One-step Add Member**: Saves member details, plan, and first payment atomically (all or nothing).
- **Renew & Collect Dues**: Live preview of new end date and remaining balance before saving.
- **Receipts & WhatsApp**: Printable receipt page + one-tap `wa.me/91...` links with editable templates for Welcome, Expiring, Expired, and Dues reminders.
- **Reports & Excel Export**: Monthly collection, payment method breakdown, new vs. expired members, and `.xlsx` export of Members, Memberships, and Payments.
- **Safe Data**: Members are archived (not deleted) and can be restored; wrong payments are cancelled with a reason and kept in history; photos and gym logo are resized to max 400 px and stored in the database so free hosting never loses them.
- **Installable PWA**: Add to Home Screen on Android and iPhone.

## Folder Structure

```
gym-manager/
├── app/
│   ├── __init__.py          # App factory, Jinja filters, global login guard
│   ├── config.py            # SQLite (dev) / PostgreSQL (prod) configuration
│   ├── models.py            # Owner, GymSettings, Plan, Member, Membership, Payment
│   ├── cli.py               # create-owner, reset-password, seed-demo
│   ├── utils.py             # IST timezone, INR formatting, date math, image resize, WhatsApp links
│   ├── auth.py              # Login, logout, 5-attempt lockout
│   ├── routes/
│   │   ├── main.py          # /health, dashboard, DB media serving
│   │   ├── members.py       # Member list, add, profile, edit, archive, restore
│   │   ├── memberships.py   # Renew, add payment, cancel payment, receipt
│   │   ├── reports.py       # Monthly reports & Excel export
│   │   └── settings.py      # Gym details, logo, plans, WhatsApp templates, password
│   ├── static/              # CSS, JS, PWA manifest & icons
│   └── templates/           # Bootstrap 5 Jinja templates
├── migrations/              # Flask-Migrate / Alembic database migrations
├── tests/                   # Automated pytest suite
├── .env.example
├── requirements.txt
└── wsgi.py
```

## Design Decisions (Where Not Specified)

- **Active Members card**: Counts both `Active` and `Expiring` (within 7 days) members so the owner sees everyone currently valid.
- **Receipt numbers**: Generated as `RCP-YYYYMMDD-XXXX` (e.g., `RCP-20261226-A3F1`).
- **Pagination**: 20 members per page.
- **Password minimum**: 6 characters for owner account creation and password changes.
- **Default plans**: Monthly (₹1,000), Quarterly (₹2,700), Half-yearly (₹5,000), Yearly (₹9,000) — editable in Settings.

---

## 1. Run Locally (Beginner-Friendly)

### Windows (PowerShell)

1. Open PowerShell in the `gym-manager` folder.
2. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and set a random `SECRET_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
5. Apply database migrations:
   ```powershell
   $env:FLASK_APP = "wsgi.py"
   python -m flask db upgrade
   ```
6. Create the owner account:
   ```powershell
   python -m flask create-owner
   ```
7. *(Optional, local testing only)* Load clearly fake demo members:
   ```powershell
   python -m flask seed-demo
   ```
8. Start the app:
   ```powershell
   python -m flask run
   ```
   Open `http://127.0.0.1:5000` in your browser.

### Resetting a Forgotten Password

```powershell
python -m flask reset-password
```

---

## 2. Deploy on Render + Neon (Free Tier)

### Step A: Create a free PostgreSQL database on Neon
1. Sign up at [neon.tech](https://neon.tech) and create a new project (choose **Mumbai / ap-south-1** if available).
2. Copy the **Connection String** (looks like `postgresql://user:pass@ep-xxxx.ap-south-1.aws.neon.tech/neondb?sslmode=require`).

### Step B: Deploy the web app on Render
1. Push this `gym-manager` folder to a GitHub repository.
2. Sign up at [render.com](https://render.com) → **New +** → **Web Service** → connect your GitHub repo.
3. Configure:
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt && flask db upgrade`
   - **Start Command**: `gunicorn wsgi:app`
   - **Plan**: Free
4. Add **Environment Variables** in Render:
   - `FLASK_APP` = `wsgi.py`
   - `SECRET_KEY` = *(click "Generate" or paste a long random string)*
   - `DATABASE_URL` = *(paste your Neon connection string)*
   - `SESSION_COOKIE_SECURE` = `1`
5. Deploy! Once live, open Render's **Shell** tab (or run locally once with `DATABASE_URL` set in `.env`) and create your owner account:
   ```bash
   flask create-owner
   ```
6. On your phone, open your Render URL, log in, and use **Add to Home Screen** (Chrome on Android / Safari Share menu on iPhone).

---

## 3. Taking Backups

1. **Quick spreadsheet backup**: Go to **Reports → Export Excel** to download all members, memberships, and payments in one `.xlsx` file.
2. **Full database backup (PostgreSQL / Neon)**:
   ```bash
   pg_dump "$DATABASE_URL" > gym_backup_$(date +%F).sql
   ```
   (Neon also provides automatic point-in-time history in its dashboard.)

---

## 4. Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
