"""Sadaqah Circle - Masjid Noor building fund tracker.  Run:  uvicorn app.main:app --reload"""
import logging

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config, db as D, queries as Q, util as U
from .core import (Redirect, check_pw, clear_failures, csrf_protect, current_user, flash, hash_pw,
                   note_failure, password_problem, render, require, safe_next, too_many_attempts)

log = logging.getLogger("sadaqah")
D.init()

from . import demo  # noqa: E402

demo.ensure_demo()

app = FastAPI(title="Sadaqah Circle", docs_url=None, redoc_url=None, openapi_url=None,
              dependencies=[Depends(csrf_protect)])
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, session_cookie="sadaqah_session",
                   max_age=config.SESSION_HOURS * 3600, same_site="lax", https_only=config.HTTPS_ONLY)
app.mount("/static", StaticFiles(directory=config.APP_DIR / "static"), name="static")

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; script-src 'self'; form-action 'self' https://wa.me; "
       "frame-ancestors 'none'; base-uri 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("Content-Security-Policy", CSP)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith(("/admin", "/me", "/account", "/receipts")):
        resp.headers["Cache-Control"] = "no-store"  # private financial pages
    return resp


# ---------------------------------------------------------------- errors
@app.exception_handler(Redirect)
async def on_redirect(request: Request, exc: Redirect):
    return RedirectResponse(exc.url, status_code=303)


TITLES = {400: "Please try again", 403: "No access", 404: "Page not found", 405: "Not allowed",
          429: "Too many attempts", 500: "Something went wrong"}


def error_page(request, code, msg):
    try:
        return render(request, "error.html", status_code=code, code=code, title=TITLES.get(code, "Error"), msg=msg)
    except Exception:  # never fail while showing an error
        return PlainTextResponse(f"{code}: {msg}", status_code=code)


@app.exception_handler(HTTPException)
async def on_http_error(request: Request, exc: HTTPException):
    msg = exc.detail if exc.status_code != 404 or exc.detail != "Not Found" else \
        "We couldn't find that page. It may have moved, or the link is incomplete."
    return error_page(request, exc.status_code, msg)


@app.exception_handler(404)
async def on_404(request: Request, exc):
    return error_page(request, 404, "We couldn't find that page. It may have moved, or the link is incomplete.")


@app.exception_handler(RequestValidationError)
async def on_validation(request: Request, exc):
    return error_page(request, 400, "Some information in the address or form was missing or not valid.")


@app.exception_handler(Exception)
async def on_crash(request: Request, exc: Exception):
    log.exception("Unhandled error on %s", request.url.path)
    return error_page(request, 500, "The error has been logged. Please try again, and tell the administrator "
                                    "if it keeps happening.")


# ---------------------------------------------------------------- public
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    with D.tx() as c:
        s = D.settings(c)
        t = Q.totals(c, s)
        m = config.today().strftime("%Y-%m")
        this_month, _ = Q.month_flow(c, m)
        members = c.execute("SELECT COUNT(*) FROM users WHERE role='member' AND active=1").fetchone()[0]
    milestones = [25, 50, 75, 100]
    return render(request, "public.html", staff_ui=False, t=t, this_month=this_month, m=m,
                  members=members, milestones=milestones)


@app.get("/health", response_class=PlainTextResponse)
def health():
    return "ok"


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    if config.DEMO_MODE:
        return "User-agent: *\nDisallow: /\n"
    return "User-agent: *\nDisallow: /admin\nDisallow: /me\nDisallow: /receipts\n"


# ---------------------------------------------------------------- sign in / out
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    u = current_user(request)
    if u:
        return RedirectResponse("/admin" if u["role"] != "member" else "/me", 303)
    return render(request, "login.html", staff_ui=False)


@app.post("/login")
async def login(request: Request):
    f = await request.form()
    ident = str(f.get("login", "")).strip()
    pw = str(f.get("password", ""))
    ip = request.client.host if request.client else "-"
    if config.TRUST_PROXY:
        ip = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", ip).split(",")[0].strip()
    key = f"{ip}|{ident.lower()}"
    if too_many_attempts(key):
        raise HTTPException(429, "Too many wrong attempts. Please wait 15 minutes and try again, "
                                 "or ask a committee member to reset your password.")
    try:
        phone = U.norm_phone(ident) if any(ch.isdigit() for ch in ident) and "@" not in ident else ""
    except ValueError:
        phone = ""
    with D.tx() as c:
        u = c.execute("SELECT * FROM users WHERE active=1 AND (lower(email)=? OR (phone!='' AND phone=?) OR upper(code)=?)",
                      (ident.lower(), phone, ident.upper())).fetchone()
        ok = bool(u) and check_pw(pw, u["password_hash"])
        if ok:
            c.execute("UPDATE users SET last_login=CURRENT_TIMESTAMP WHERE id=?", (u["id"],))
    if not ok:
        note_failure(key)
        flash(request, "That sign-in didn't match. Check your phone number, email or member code, and your password.",
              "error")
        return RedirectResponse("/login", 303)
    clear_failures(key)
    nxt = request.session.get("next")
    request.session.clear()
    request.session.update(uid=u["id"], ver=u["session_ver"])
    default = "/admin" if u["role"] != "member" else "/me"
    if u["role"] == "member" and nxt and nxt.startswith("/admin"):
        nxt = None
    return RedirectResponse(safe_next(nxt, default), 303)


@app.post("/logout")
async def logout(request: Request):
    request.session.clear()
    flash(request, "You have signed out. Assalamu alaikum.", "info")
    return RedirectResponse("/", 303)


# ---------------------------------------------------------------- member area
@app.get("/me", response_class=HTMLResponse)
def my_giving(request: Request, u=Depends(require("member"))):
    year = config.today().year
    with D.tx() as c:
        s = D.settings(c)
        rows = c.execute("SELECT * FROM donations WHERE user_id=? AND voided=0 ORDER BY paid_on DESC, id DESC",
                         (u["id"],)).fetchall()
        t = Q.totals(c, s)
    paid = {}
    for r in rows:
        if r["kind"] == "monthly" and r["for_month"]:
            paid[r["for_month"]] = paid.get(r["for_month"], 0) + r["amount"]
    joined = (u["joined_on"] or "2000-01")[:7]
    grid = []
    for i in range(1, 13):
        k = f"{year}-{i:02d}"
        state = "future" if k > config.today().strftime("%Y-%m") or k < joined else (
            "done" if u["pledge"] and paid.get(k, 0) >= u["pledge"] else ("part" if paid.get(k) else "open"))
        grid.append((k, state, paid.get(k, 0)))
    return render(request, "me.html", staff_ui=False, rows=rows, mine=sum(r["amount"] for r in rows),
                  grid=grid, year=year, t=t)


@app.get("/receipts/{did}", response_class=HTMLResponse)
def receipt(request: Request, did: int, u=Depends(require("member"))):
    with D.tx() as c:
        d = c.execute("""SELECT d.*, m.name AS member_name, m.code AS member_code, m.phone AS member_phone,
                         r.name AS recorder FROM donations d LEFT JOIN users m ON m.id=d.user_id
                         LEFT JOIN users r ON r.id=d.created_by WHERE d.id=?""", (did,)).fetchone()
    if not d or (u["role"] == "member" and d["user_id"] != u["id"]):
        raise HTTPException(404, "Receipt not found.")
    return render(request, "receipt.html", staff_ui=False, d=d)


# ---------------------------------------------------------------- my account (everyone)
@app.get("/account", response_class=HTMLResponse)
def account(request: Request, u=Depends(require("member"))):
    return render(request, "account.html", staff_ui=u["role"] != "member")


@app.post("/account/password")
async def change_password(request: Request, u=Depends(require("member"))):
    if config.DEMO_MODE:
        flash(request, "Changing passwords is turned off on the demo site, so everyone can keep using the shared login.",
              "info")
        return RedirectResponse("/account", 303)
    f = await request.form()
    cur, new, again = (str(f.get(k, "")) for k in ("current", "new", "again"))
    problem = None
    if not check_pw(cur, u["password_hash"]):
        problem = "Your current password is not correct."
    elif new != again:
        problem = "The two new passwords don't match."
    elif new == cur:
        problem = "Choose a password that is different from the current one."
    else:
        problem = password_problem(new)
    if problem:
        flash(request, problem, "error")
        return RedirectResponse("/account", 303)
    with D.tx() as c:
        c.execute("UPDATE users SET password_hash=?, must_change_pw=0, session_ver=session_ver+1 WHERE id=?",
                  (hash_pw(new), u["id"]))
        D.audit(c, u["id"], "changed own password", "user", u["id"])
        ver = c.execute("SELECT session_ver FROM users WHERE id=?", (u["id"],)).fetchone()[0]
    request.session["ver"] = ver  # stay signed in here, sign out other devices
    flash(request, "Password changed. Other devices have been signed out.")
    return RedirectResponse("/admin" if u["role"] != "member" else "/me", 303)


@app.post("/account/preferences")
async def preferences(request: Request, u=Depends(require("member"))):
    f = await request.form()
    try:
        email = U.clean_email(f.get("email"))
    except ValueError as e:
        flash(request, str(e), "error")
        return RedirectResponse("/account", 303)
    with D.tx() as c:
        c.execute("UPDATE users SET email=?, wa_optin=?, email_optin=?, anonymous=? WHERE id=?",
                  (email or None, 1 if f.get("wa_optin") else 0, 1 if f.get("email_optin") else 0,
                   1 if f.get("anonymous") else 0, u["id"]))
        D.audit(c, u["id"], "updated own preferences", "user", u["id"])
    flash(request, "Your preferences are saved.")
    return RedirectResponse("/account", 303)


from . import admin, admin_people, admin_messages, admin_settings  # noqa: E402

for module in (admin, admin_people, admin_messages, admin_settings):
    app.include_router(module.router)
