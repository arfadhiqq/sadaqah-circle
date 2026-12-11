"""Shared web plumbing: templates, sign-in, roles, CSRF, flash messages."""
import hashlib
import hmac
import os
import secrets
import time
from urllib.parse import quote

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from . import config, db as D, util as U

# ---------------------------------------------------------------- roles
ROLES = ["member", "collector", "treasurer", "owner"]
ROLE_LEVEL = {r: i for i, r in enumerate(ROLES)}
ROLE_LABEL = {"member": "Member", "collector": "Collector", "treasurer": "Treasurer", "owner": "Owner"}
ROLE_HELP = {
    "collector": "Records monthly collections, adds members and sends reminders.",
    "treasurer": "Everything a collector does, plus income, expenses, corrections, reports and imports.",
    "owner": "Full access, including settings and team accounts.",
}
METHODS = {"cash": "Cash", "bank": "Bank transfer", "online": "Online / card", "cheque": "Cheque"}
EXPENSE_CATEGORIES = ["Construction", "Materials", "Professional fees", "Approvals & permits",
                      "Bank charges", "Printing & communication", "Other"]

# ---------------------------------------------------------------- passwords
def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 310_000)
    return f"pbkdf2${salt.hex()}${h.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        parts = stored.split("$")
        salt, h = parts[-2], parts[-1]
        rounds = 310_000 if parts[0] == "pbkdf2" else 200_000  # first version used 200k
        new = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), rounds)
        return hmac.compare_digest(new.hex(), h)
    except (ValueError, IndexError):
        return False


def temp_password() -> str:
    # easy to read aloud / type on a phone: no 0/O, 1/l
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(2))


def password_problem(pw: str) -> str | None:
    if len(pw) < 8:
        return "Use at least 8 characters."
    if pw.lower() in {"password", "12345678", "123456789", "masjidnoor", "sadaqah123"}:
        return "That password is too easy to guess."
    return None


# ---------------------------------------------------------------- login throttling
_FAILS: dict[str, list[float]] = {}


def too_many_attempts(key: str) -> bool:
    now = time.time()
    _FAILS[key] = [t for t in _FAILS.get(key, []) if now - t < 900]
    return len(_FAILS[key]) >= 6


def note_failure(key: str):
    _FAILS.setdefault(key, []).append(time.time())


def clear_failures(key: str):
    _FAILS.pop(key, None)


# ---------------------------------------------------------------- redirects & errors
class Redirect(Exception):
    def __init__(self, url: str):
        self.url = url


def safe_next(url: str | None, default: str) -> str:
    return url if url and url.startswith("/") and not url.startswith("//") else default


# ---------------------------------------------------------------- session user
def current_user(request: Request):
    if hasattr(request.state, "user"):
        return request.state.user
    user = None
    uid, ver = request.session.get("uid"), request.session.get("ver")
    if uid:
        with D.tx() as c:
            user = c.execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone()
        if user and user["session_ver"] != ver:  # password changed or account reset elsewhere
            user = None
            request.session.pop("uid", None)
    request.state.user = user
    return user


def level(user) -> int:
    return ROLE_LEVEL.get(user["role"], -1) if user else -1


def require(role: str = "member"):
    """Dependency: signed in with at least this role."""
    need = ROLE_LEVEL[role]

    def dep(request: Request):
        u = current_user(request)
        if not u:
            request.session["next"] = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            raise Redirect("/login")
        if u["must_change_pw"] and request.url.path not in ("/account", "/account/password", "/logout"):
            flash(request, "Please choose your own password before continuing.", "info")
            raise Redirect("/account")
        if level(u) < need:
            raise HTTPException(403, "Your account does not have access to this page. "
                                     "Ask the masjid committee if you need it.")
        return u

    return dep


# ---------------------------------------------------------------- CSRF
def csrf_token(request: Request) -> str:
    tok = request.session.get("csrf")
    if not tok:
        tok = request.session["csrf"] = secrets.token_urlsafe(24)
    return tok


async def csrf_protect(request: Request):
    """App-wide dependency: every POST must carry the session's form token."""
    if request.method != "POST":
        return
    form = await request.form()
    sent = str(form.get("csrf") or request.headers.get("x-csrf-token") or "")
    if not sent or not secrets.compare_digest(sent, request.session.get("csrf", "")):
        raise HTTPException(400, "This form expired. Go back, refresh the page and try again.")


# ---------------------------------------------------------------- flash messages
def flash(request: Request, text: str, kind: str = "ok", link: str = "", link_text: str = ""):
    """kind: ok | info | error. Optional link is shown as a button inside the message."""
    request.session.setdefault("flash", []).append([kind, text, link, link_text])


# ---------------------------------------------------------------- templates
def _local(ts) -> str:
    """SQLite stores CURRENT_TIMESTAMP in UTC; show it in the masjid's time zone."""
    from datetime import datetime, timezone
    try:
        dt = datetime.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return str(ts or "")
    return dt.astimezone(config.TZ).strftime("%d %b %Y, %I:%M %p").lstrip("0")



templates = Jinja2Templates(directory=str(config.APP_DIR / "templates"))
_env = templates.env
_env.filters.update(
    money=U.money, money0=lambda c: U.money(c, decimals=False), mlabel=U.month_label, mshort=U.month_short,
    nicedate=U.nice_date, initials=U.initials, phone=U.show_phone, words=U.amount_in_words,
    urlq=lambda s: quote(str(s or "")), local=lambda ts: _local(ts),
)
_env.globals.update(ROLE_LABEL=ROLE_LABEL, METHODS=METHODS, ROLE_LEVEL=ROLE_LEVEL,
                    EXPENSE_CATEGORIES=EXPENSE_CATEGORIES, MAX_STAFF=config.MAX_STAFF,
                    DEMO_MODE=config.DEMO_MODE)

NAV = [  # (min role, href, label, icon)
    ("collector", "/admin", "Dashboard", "grid"),
    ("collector", "/admin/members", "Members", "users"),
    ("collector", "/admin/collection", "Collection", "coins"),
    ("treasurer", "/admin/money", "Income & Expense", "ledger"),
    ("treasurer", "/admin/reports", "Reports", "chart"),
    ("collector", "/admin/reminders", "Reminders", "bell"),
]
NAV_ADMIN = [
    ("owner", "/admin/settings", "Settings", "gear"),
    ("owner", "/admin/team", "Team", "shield"),
    ("owner", "/admin/activity", "Activity log", "clock"),
]


def render(request: Request, name: str, status_code: int = 200, **ctx):
    user = current_user(request) if "user" not in ctx else ctx["user"]
    with D.tx() as c:
        s = D.settings(c)
    lv = level(user)
    adj = int(s.get("hijri_adjust") or 0)
    today = config.today()
    ctx.update(
        request=request, user=user, s=s, csrf=csrf_token(request), lv=lv,
        flashes=request.session.pop("flash", []), path=request.url.path,
        nav=[n for n in NAV if lv >= ROLE_LEVEL[n[0]]],
        nav_admin=[n for n in NAV_ADMIN if lv >= ROLE_LEVEL[n[0]]],
        today=today, today_hijri=U.hijri_label(today, adj),
        hijri=lambda d: U.hijri_label(d, adj),
    )
    ctx.setdefault("staff_ui", request.url.path.startswith("/admin") and lv >= 1)
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)
