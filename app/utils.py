import io
import re
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from PIL import Image, ImageOps

IST = ZoneInfo("Asia/Kolkata")
ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_DIMENSION = 400


def ist_now() -> datetime:
    return datetime.now(IST)


def ist_today() -> date:
    return ist_now().date()


def calculate_end_date(start_date: date, duration_months: int) -> date:
    """End date is start_date plus duration_months, minus one day."""
    return start_date + relativedelta(months=duration_months) - timedelta(days=1)


def default_renewal_start_date(current_end_date: date | None, today: date | None = None) -> date:
    """Renewal starts the day after current end date, or today if already expired/none."""
    today = today or ist_today()
    if current_end_date is None or current_end_date < today:
        return today
    return current_end_date + timedelta(days=1)


def format_date_indian(value: date | datetime | None) -> str:
    """Format date as '26 Dec 2026'."""
    if value is None:
        return "—"
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(IST)
        value = value.date()
    return f"{value.day} {value.strftime('%b %Y')}"


def format_inr(value: Decimal | int | float | str | None) -> str:
    """Format money in rupees with Indian digit grouping (e.g. ₹1,23,456)."""
    if value is None:
        return "₹0"
    try:
        dec = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return "₹0"

    sign = "-" if dec < 0 else ""
    dec = abs(dec)

    integer_part = int(dec)
    frac_part = dec - integer_part

    s = str(integer_part)
    if len(s) <= 3:
        grouped = s
    else:
        last3 = s[-3:]
        rest = s[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3

    if frac_part > 0:
        frac_str = f"{frac_part:.2f}"[1:]  # '.50'
        return f"{sign}₹{grouped}{frac_str}"
    return f"{sign}₹{grouped}"


def parse_decimal(raw: str | None, default: Decimal | None = None) -> Decimal | None:
    if raw is None:
        return default
    cleaned = raw.strip().replace(",", "").replace("₹", "")
    if cleaned == "":
        return default
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def validate_phone(raw: str | None) -> str | None:
    """Return 10-digit Indian phone number or None if invalid."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789012345":
        return digits
    return None


def generate_receipt_number(today: date | None = None) -> str:
    today = today or ist_today()
    suffix = secrets.token_hex(2).upper()
    return f"RCP-{today.strftime('%Y%m%d')}-{suffix}"


def process_uploaded_image(file_storage) -> tuple[bytes, str]:
    """Validate JPG/PNG up to 5 MB and resize to max 400px. Returns (bytes, mime)."""
    if not file_storage or not file_storage.filename:
        raise ValueError("No file selected.")

    raw_bytes = file_storage.read()
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Image must be 5 MB or smaller.")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.verify()
        img = Image.open(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise ValueError("Please upload a valid JPG or PNG image.") from exc

    fmt = (img.format or "").upper()
    if fmt not in ("JPEG", "PNG"):
        raise ValueError("Only JPG and PNG images are allowed.")

    img = ImageOps.exif_transpose(img)
    img.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

    out = io.BytesIO()
    if fmt == "PNG":
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        img.save(out, format="PNG", optimize=True)
        return out.getvalue(), "image/png"

    if img.mode != "RGB":
        img = img.convert("RGB")
    img.save(out, format="JPEG", quality=82, optimize=True)
    return out.getvalue(), "image/jpeg"


def build_whatsapp_url(phone_10: str, message: str) -> str:
    return f"https://wa.me/91{phone_10}?text={quote(message)}"


def render_wa_template(
    template: str,
    *,
    name: str = "",
    plan: str = "",
    end_date: str = "",
    amount: str = "",
    gym_name: str = "",
) -> str:
    class SafeDict(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    return template.format_map(
        SafeDict(
            name=name,
            plan=plan,
            end_date=end_date,
            amount=amount,
            gym_name=gym_name,
        )
    )
