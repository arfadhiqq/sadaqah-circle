"""Small helpers: money, dates (Gregorian + Hijri), phone numbers, words."""
import math
import re
from datetime import date, datetime

from . import config

# ---------------------------------------------------------------- money
def money(cents, symbol="Rs", decimals=True) -> str:
    v = (cents or 0) / 100
    sign, v = ("−", -v) if v < 0 else ("", v)
    return f"{sign}{symbol} {v:,.2f}" if decimals else f"{sign}{symbol} {v:,.0f}"


def parse_amount(text, allow_zero=False) -> int:
    """'1,500' / '1500.5' -> cents. Raises ValueError with a friendly message."""
    s = str(text or "").replace(",", "").replace("Rs", "").strip()
    if not s:
        raise ValueError("Enter an amount.")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", s):
        raise ValueError("Enter the amount as a number, for example 1500 or 1500.50.")
    v = round(float(s) * 100)
    if v == 0 and not allow_zero:
        raise ValueError("The amount must be more than zero.")
    if v > 100_000_000_00:
        raise ValueError("That amount is too large. Check the number of zeros.")
    return v


def amount_in_words(cents) -> str:
    ones = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
            "fifteen sixteen seventeen eighteen nineteen").split()
    tens = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()

    def words(n):
        if n < 20:
            return ones[n]
        if n < 100:
            return tens[n // 10] + ("-" + ones[n % 10] if n % 10 else "")
        if n < 1000:
            return ones[n // 100] + " hundred" + (" and " + words(n % 100) if n % 100 else "")
        for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
            if n >= size:
                rest = n % size
                return words(n // size) + " " + name + ((" " if rest >= 100 else " and ") + words(rest) if rest else "")
        return ""

    rupees, cts = divmod(int(cents or 0), 100)
    out = "Rupees " + words(rupees)
    if cts:
        out += " and cents " + words(cts)
    return (out + " only").capitalize()


# ---------------------------------------------------------------- dates
def parse_date(text, field="date") -> date:
    try:
        d = date.fromisoformat(str(text or "").strip())
    except ValueError:
        raise ValueError(f"Enter a valid {field}.")
    if d.year < 2000 or d > config.today().replace(year=config.today().year + 1):
        raise ValueError(f"The {field} looks wrong. Check the year.")
    return d


def parse_month(text) -> str:
    s = str(text or "").strip()
    return s if re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", s) else config.today().strftime("%Y-%m")


def month_label(m) -> str:
    try:
        return datetime.strptime(m, "%Y-%m").strftime("%B %Y")
    except (TypeError, ValueError):
        return "—"


def month_short(m) -> str:
    return datetime.strptime(m, "%Y-%m").strftime("%b")


def month_add(m, n) -> str:
    y, mo = map(int, m.split("-"))
    idx = y * 12 + (mo - 1) + n
    return f"{idx // 12}-{idx % 12 + 1:02d}"


def nice_date(d) -> str:
    if not d:
        return "—"
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except ValueError:
            return d
    return f"{d.day} {d.strftime('%b %Y')}"


HIJRI_MONTHS = ["Muharram", "Safar", "Rabi al-Awwal", "Rabi al-Thani", "Jumada al-Ula",
                "Jumada al-Akhirah", "Rajab", "Sha'ban", "Ramadan", "Shawwal",
                "Dhu al-Qa'dah", "Dhu al-Hijjah"]
_EPOCH = 1948439.5


def _islamic_to_jd(y, m, d):
    return d + math.ceil(29.5 * (m - 1)) + (y - 1) * 354 + math.floor((3 + 11 * y) / 30) + _EPOCH - 1


def to_hijri(d: date, adjust: int = 0):
    """Tabular (arithmetic) Hijri calendar. May differ from local moon sighting by a day or two;
    the 'Hijri adjustment' setting corrects that."""
    jd = d.toordinal() + 1721424.5 + adjust
    jd = math.floor(jd) + 0.5
    y = math.floor((30 * (jd - _EPOCH) + 10646) / 10631)
    m = min(12, math.ceil((jd - (29 + _islamic_to_jd(y, 1, 1))) / 29.5) + 1)
    day = int(jd - _islamic_to_jd(y, m, 1) + 1)
    return y, m, day


def hijri_label(d, adjust=0) -> str:
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except ValueError:
            return ""
    y, m, day = to_hijri(d, adjust)
    return f"{day} {HIJRI_MONTHS[m - 1]} {y} AH"


# ---------------------------------------------------------------- people
def norm_phone(text) -> str:
    """Sri Lankan friendly: 077 123 4567 / +94 77 123 4567 -> 94771234567. '' if empty."""
    d = re.sub(r"\D", "", str(text or ""))
    if not d:
        return ""
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("0") and len(d) == 10:
        d = "94" + d[1:]
    elif len(d) == 9 and d.startswith("7"):
        d = "94" + d
    if d.startswith("94") and len(d) != 11:
        raise ValueError("Enter a valid Sri Lankan mobile number, for example 077 123 4567.")
    if not 8 <= len(d) <= 15:
        raise ValueError("Enter a valid phone number with country code.")
    return d


def show_phone(p) -> str:
    if p and p.startswith("94") and len(p) == 11:
        return f"0{p[2:4]} {p[4:7]} {p[7:]}"
    return f"+{p}" if p else ""


def initials(name) -> str:
    parts = [p for p in re.split(r"\s+", (name or "").strip()) if p and p[0].isalpha()]
    return ((parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")) if parts else "?").upper()


def clean_email(text) -> str:
    e = str(text or "").strip().lower()
    if e and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e):
        raise ValueError("Enter a valid email address.")
    return e
