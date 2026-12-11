"""Members: list, add, edit, profile, password reset, CSV import."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import config, db as D, messaging as M, queries as Q, util as U
from .core import flash, hash_pw, render, require, temp_password

router = APIRouter(prefix="/admin/members")


@router.get("", response_class=HTMLResponse)
def members(request: Request, q: str = "", area: str = "", status: str = "active", u=Depends(require("collector"))):
    m = config.today().strftime("%Y-%m")
    like = f"%{q.strip()}%"
    digits = "".join(ch for ch in q if ch.isdigit()).lstrip("0")
    plike = f"%{digits}%" if digits else like
    with D.tx() as c:
        rows = c.execute(
            """SELECT u.*, COALESCE((SELECT SUM(amount) FROM donations d WHERE d.user_id=u.id AND d.for_month=?
                                     AND d.kind='monthly' AND d.voided=0),0) AS this_month,
                      COALESCE((SELECT SUM(amount) FROM donations d WHERE d.user_id=u.id AND d.voided=0),0) AS lifetime
               FROM users u WHERE u.role='member' AND u.active=? AND (?='' OR u.area=?)
               AND (u.name LIKE ? OR u.code LIKE ? OR u.phone LIKE ? OR u.email LIKE ? OR u.address LIKE ?)
               ORDER BY u.name COLLATE NOCASE""",
            (m, 0 if status == "inactive" else 1, area, area, like, like, plike, like, like)).fetchall()
        areas = Q.areas(c)
        counts = c.execute("SELECT SUM(active=1), SUM(active=0) FROM users WHERE role='member'").fetchone()
    return render(request, "admin/members.html", rows=rows, q=q, area=area, status=status, areas=areas,
                  m=m, active_n=counts[0] or 0, inactive_n=counts[1] or 0)


def _member_from_form(f) -> tuple[dict, dict]:
    v = {k: str(f.get(k) or "").strip() for k in ("name", "phone", "email", "address", "area", "pledge",
                                                   "joined_on", "notes")}
    errors = {}
    if len(v["name"]) < 2:
        errors["name"] = "Enter the member's full name."
    try:
        v["phone_n"] = U.norm_phone(v["phone"])
    except ValueError as e:
        errors["phone"] = str(e)
    try:
        v["email_n"] = U.clean_email(v["email"])
    except ValueError as e:
        errors["email"] = str(e)
    try:
        v["pledge_c"] = U.parse_amount(v["pledge"] or "0", allow_zero=True)
    except ValueError as e:
        errors["pledge"] = str(e)
    try:
        v["joined"] = U.parse_date(v["joined_on"] or config.today().isoformat(), "start date").isoformat()
    except ValueError as e:
        errors["joined_on"] = str(e)
    v.update(wa_optin=1 if f.get("wa_optin") else 0, email_optin=1 if f.get("email_optin") else 0,
             anonymous=1 if f.get("anonymous") else 0,
             active=1 if (f.get("active") or not f.get("active_present")) else 0)
    return v, errors


def _clash(c, v, mid=0) -> dict:
    errors = {}
    if v.get("phone_n") and c.execute("SELECT 1 FROM users WHERE phone=? AND id!=?", (v["phone_n"], mid)).fetchone():
        errors["phone"] = "Another person already uses this phone number."
    if v.get("email_n") and c.execute("SELECT 1 FROM users WHERE lower(email)=? AND id!=?", (v["email_n"], mid)).fetchone():
        errors["email"] = "Another person already uses this email address."
    return errors


@router.get("/new", response_class=HTMLResponse)
def new_member(request: Request, u=Depends(require("collector"))):
    with D.tx() as c:
        s = D.settings(c)
        areas = Q.areas(c)
    v = {"pledge": f"{int(s['monthly_amount']) / 100:.2f}", "joined_on": config.today().isoformat(),
         "wa_optin": 1, "email_optin": 1, "active": 1}
    return render(request, "admin/member_form.html", m=None, v=v, errors={}, areas=areas)


@router.post("/new")
async def create_member(request: Request, u=Depends(require("collector"))):
    f = await request.form()
    v, errors = _member_from_form(f)
    with D.tx() as c:
        errors.update(_clash(c, v))
        if errors:
            return render(request, "admin/member_form.html", status_code=400, m=None, v=v, errors=errors,
                          areas=Q.areas(c))
        code = Q.next_member_code(c)
        pw = temp_password()
        cur = c.execute(
            """INSERT INTO users(role,code,name,phone,email,address,area,pledge,joined_on,wa_optin,email_optin,
                                 anonymous,notes,password_hash,must_change_pw)
               VALUES('member',?,?,?,?,?,?,?,?,?,?,?,?,?,1)""",
            (code, v["name"], v["phone_n"] or None, v["email_n"] or None, v["address"], v["area"], v["pledge_c"],
             v["joined"], v["wa_optin"], v["email_optin"], v["anonymous"], v["notes"], hash_pw(pw)))
        mid = cur.lastrowid
        D.audit(c, u["id"], "added member", "user", mid, f"{code} {v['name']}")
    request.session["new_login"] = {"id": mid, "password": pw}
    flash(request, f"{v['name']} added as {code}.")
    return RedirectResponse(f"/admin/members/{mid}", 303)


@router.get("/import", response_class=HTMLResponse)
def import_page(request: Request, u=Depends(require("treasurer"))):
    return render(request, "admin/import.html", errors=[], done=None)


@router.get("/import/template.csv")
def import_template(u=Depends(require("treasurer"))):
    body = ("\ufeffname,phone,email,address,area,monthly_pledge,joined_on\n"
            "Mohamed Rizwan,077 123 4567,rizwan@example.com,\"No. 12, Main Street\",North,1000,2026-01-01\n")
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="members-template.csv"'})


@router.post("/import", response_class=HTMLResponse)
async def import_members(request: Request, u=Depends(require("treasurer"))):
    f = await request.form()
    up = f.get("file")
    if not up or not getattr(up, "filename", ""):
        flash(request, "Choose a CSV file to import.", "error")
        return RedirectResponse("/admin/members/import", 303)
    raw = await up.read()
    if len(raw) > 2_000_000:
        flash(request, "That file is too large. Import up to a few thousand rows at a time.", "error")
        return RedirectResponse("/admin/members/import", 303)
    text = None
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    reader = csv.DictReader(io.StringIO(text or ""))
    headers = {h.strip().lower() for h in (reader.fieldnames or [])}
    if "name" not in headers:
        flash(request, "The file needs a header row with at least a 'name' column. Download the template to see the format.",
              "error")
        return RedirectResponse("/admin/members/import", 303)
    errors, good, seen = [], [], set()
    with D.tx() as c:
        default = D.settings(c)["monthly_amount"]
        for i, row in enumerate(reader, start=2):
            row = {(k or "").strip().lower(): (val or "").strip() for k, val in row.items()}
            if not any(row.values()):
                continue
            v, errs = _member_from_form({"name": row.get("name"), "phone": row.get("phone"), "email": row.get("email"),
                                         "address": row.get("address"), "area": row.get("area"),
                                         "pledge": row.get("monthly_pledge") or f"{int(default) / 100:.2f}",
                                         "joined_on": row.get("joined_on"), "wa_optin": 1, "email_optin": 1})
            errs.update(_clash(c, v))
            if v.get("phone_n") and v["phone_n"] in seen:
                errs["phone"] = "This phone number appears twice in the file."
            seen.add(v.get("phone_n"))
            if errs:
                errors.append((i, row.get("name") or "(no name)", "; ".join(errs.values())))
            else:
                good.append(v)
        if errors:
            return render(request, "admin/import.html", status_code=400, errors=errors, done=None)
        for v in good:
            code = Q.next_member_code(c)
            c.execute("""INSERT INTO users(role,code,name,phone,email,address,area,pledge,joined_on,password_hash,
                         must_change_pw) VALUES('member',?,?,?,?,?,?,?,?,?,1)""",
                      (code, v["name"], v["phone_n"] or None, v["email_n"] or None, v["address"], v["area"],
                       v["pledge_c"], v["joined"], hash_pw(temp_password())))
        D.audit(c, u["id"], "imported members", "user", None, f"{len(good)} rows")
    return render(request, "admin/import.html", errors=[], done=len(good))


@router.get("/{mid}", response_class=HTMLResponse)
def profile(request: Request, mid: int, year: int = 0, u=Depends(require("collector"))):
    year = year or config.today().year
    with D.tx() as c:
        m = c.execute("SELECT * FROM users WHERE id=? AND role='member'", (mid,)).fetchone()
        if not m:
            raise HTTPException(404, "Member not found.")
        hist = c.execute("SELECT d.*, r.name AS by_name FROM donations d LEFT JOIN users r ON r.id=d.created_by "
                         "WHERE d.user_id=? ORDER BY d.paid_on DESC, d.id DESC LIMIT 60", (mid,)).fetchall()
        msgs = c.execute("SELECT * FROM messages WHERE user_id=? ORDER BY id DESC LIMIT 5", (mid,)).fetchall()
        s = D.settings(c)
    paid = {}
    for d in hist:
        if not d["voided"] and d["kind"] == "monthly":
            paid[d["for_month"]] = paid.get(d["for_month"], 0) + d["amount"]
    now_m, joined = config.today().strftime("%Y-%m"), (m["joined_on"] or "2000-01")[:7]
    grid = []
    for i in range(1, 13):
        k = f"{year}-{i:02d}"
        got = paid.get(k, 0)
        state = "future" if k > now_m or k < joined else (
            "done" if m["pledge"] and got >= m["pledge"] else ("part" if got else "open"))
        grid.append((k, state, got))
    new_login = request.session.pop("new_login", None)
    if new_login and new_login.get("id") != mid:
        new_login = None
    login_msg = ""
    if new_login:
        login_msg = (f"Assalamu alaikum {m['name']}. You can now see your {s['org_name']} contributions online.\n"
                     f"Sign in with your phone number or member code {m['code']}.\n"
                     f"Temporary password: {new_login['password']}\n"
                     f"You will be asked to choose your own password.")
    return render(request, "admin/member_profile.html", m=m, hist=hist, grid=grid, year=year, msgs=msgs,
                  lifetime=sum(d["amount"] for d in hist if not d["voided"]), new_login=new_login,
                  login_msg=login_msg, wa_login=M.wa_link(m["phone"], login_msg) if (new_login and m["phone"]) else "")


@router.get("/{mid}/edit", response_class=HTMLResponse)
def edit_member(request: Request, mid: int, u=Depends(require("collector"))):
    with D.tx() as c:
        m = c.execute("SELECT * FROM users WHERE id=? AND role='member'", (mid,)).fetchone()
        areas = Q.areas(c)
    if not m:
        raise HTTPException(404, "Member not found.")
    v = dict(m)
    v.update(phone=U.show_phone(m["phone"]), pledge=f"{m['pledge'] / 100:.2f}", email=m["email"] or "")
    return render(request, "admin/member_form.html", m=m, v=v, errors={}, areas=areas)


@router.post("/{mid}/edit")
async def save_member(request: Request, mid: int, u=Depends(require("collector"))):
    f = await request.form()
    v, errors = _member_from_form(f)
    with D.tx() as c:
        m = c.execute("SELECT * FROM users WHERE id=? AND role='member'", (mid,)).fetchone()
        if not m:
            raise HTTPException(404, "Member not found.")
        errors.update(_clash(c, v, mid))
        if errors:
            return render(request, "admin/member_form.html", status_code=400, m=m, v=v, errors=errors,
                          areas=Q.areas(c))
        c.execute("""UPDATE users SET name=?, phone=?, email=?, address=?, area=?, pledge=?, joined_on=?, wa_optin=?,
                     email_optin=?, anonymous=?, notes=?, active=?, session_ver=session_ver+(?) WHERE id=?""",
                  (v["name"], v["phone_n"] or None, v["email_n"] or None, v["address"], v["area"], v["pledge_c"],
                   v["joined"], v["wa_optin"], v["email_optin"], v["anonymous"], v["notes"], v["active"],
                   1 if (m["active"] and not v["active"]) else 0, mid))
        changes = []
        if m["pledge"] != v["pledge_c"]:
            changes.append(f"pledge {U.money(m['pledge'])} → {U.money(v['pledge_c'])}")
        if m["active"] != v["active"]:
            changes.append("reactivated" if v["active"] else "deactivated")
        D.audit(c, u["id"], "edited member", "user", mid, "; ".join(changes) or m["code"])
    flash(request, "Member details saved.")
    return RedirectResponse(f"/admin/members/{mid}", 303)


@router.post("/{mid}/reset-password")
async def reset_password(request: Request, mid: int, u=Depends(require("treasurer"))):
    pw = temp_password()
    with D.tx() as c:
        n = c.execute("UPDATE users SET password_hash=?, must_change_pw=1, session_ver=session_ver+1 "
                      "WHERE id=? AND role='member'", (hash_pw(pw), mid)).rowcount
        if not n:
            raise HTTPException(404, "Member not found.")
        D.audit(c, u["id"], "reset member password", "user", mid)
    request.session["new_login"] = {"id": mid, "password": pw}
    flash(request, "A new temporary password was created. Share it privately with the member.")
    return RedirectResponse(f"/admin/members/{mid}", 303)
