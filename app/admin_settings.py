"""Owner-only: fundraising settings, team accounts (fewer than 10), activity log."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import config, db as D, util as U
from .core import ROLE_HELP, flash, hash_pw, render, require, temp_password

router = APIRouter(prefix="/admin")
STAFF_ROLES = ("collector", "treasurer", "owner")


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, u=Depends(require("owner"))):
    with D.tx() as c:
        s = D.settings(c)
    return render(request, "admin/settings.html", sv=s, today_iso=config.today().isoformat())


@router.post("/settings")
async def save_settings(request: Request, u=Depends(require("owner"))):
    f = await request.form()
    try:
        vals = {
            "org_name": str(f.get("org_name", "")).strip()[:80],
            "masjid_name": str(f.get("masjid_name", "")).strip()[:80],
            "project_name": str(f.get("project_name", "")).strip()[:120],
            "target_amount": str(U.parse_amount(f.get("target"))),
            "opening_raised": str(U.parse_amount(f.get("opening") or "0", allow_zero=True)),
            "monthly_amount": str(U.parse_amount(f.get("monthly"))),
            "contact_phone": str(f.get("contact_phone", "")).strip()[:40],
            "how_to_give": str(f.get("how_to_give", "")).strip()[:600],
            "bank_details": str(f.get("bank_details", "")).strip()[:600],
            "hijri_adjust": str(max(-2, min(2, int(f.get("hijri_adjust") or 0)))),
            "wa_cost_usd": str(float(f.get("wa_cost_usd") or 0.002)),
            "usd_lkr": str(float(f.get("usd_lkr") or 300)),
        }
    except ValueError as e:
        flash(request, str(e) if "amount" in str(e).lower() or "number" in str(e).lower()
              else "Check the numbers you entered.", "error")
        return RedirectResponse("/admin/settings", 303)
    if not all(vals[k] for k in ("org_name", "masjid_name", "project_name")):
        flash(request, "Names cannot be empty.", "error")
        return RedirectResponse("/admin/settings", 303)
    with D.tx() as c:
        old = D.settings(c)
        for k, v in vals.items():
            c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, v))
        changed = [k for k in vals if old.get(k) != vals[k]]
        D.audit(c, u["id"], "changed settings", None, None, ", ".join(changed))
    flash(request, "Settings saved.")
    return RedirectResponse("/admin/settings", 303)


@router.get("/team", response_class=HTMLResponse)
def team(request: Request, u=Depends(require("owner"))):
    with D.tx() as c:
        staff = c.execute("SELECT * FROM users WHERE role!='member' ORDER BY active DESC, "
                          "CASE role WHEN 'owner' THEN 0 WHEN 'treasurer' THEN 1 ELSE 2 END, name").fetchall()
    active = sum(1 for x in staff if x["active"])
    new_login = request.session.pop("staff_login", None)
    return render(request, "admin/team.html", staff=staff, active=active, ROLE_HELP=ROLE_HELP, new_login=new_login)


def _active_staff(c) -> int:
    return c.execute("SELECT COUNT(*) FROM users WHERE role!='member' AND active=1").fetchone()[0]


def _owners(c) -> int:
    return c.execute("SELECT COUNT(*) FROM users WHERE role='owner' AND active=1").fetchone()[0]


@router.post("/team")
async def add_staff(request: Request, u=Depends(require("owner"))):
    f = await request.form()
    name, role = str(f.get("name", "")).strip(), f.get("role")
    try:
        email = U.clean_email(f.get("email"))
        phone = U.norm_phone(f.get("phone"))
    except ValueError as e:
        flash(request, str(e), "error")
        return RedirectResponse("/admin/team", 303)
    if len(name) < 2 or role not in STAFF_ROLES or not (email or phone):
        flash(request, "Enter a name, a role, and an email or phone number to sign in with.", "error")
        return RedirectResponse("/admin/team", 303)
    with D.tx() as c:
        if _active_staff(c) >= config.MAX_STAFF:
            flash(request, f"You already have {config.MAX_STAFF} active team accounts, the most allowed. "
                           "Disable one before adding another.", "error")
            return RedirectResponse("/admin/team", 303)
        if (email and c.execute("SELECT 1 FROM users WHERE lower(email)=?", (email,)).fetchone()) or \
                (phone and c.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone()):
            flash(request, "Someone already uses that email or phone number. A member can't also be a team account "
                           "with the same details — use a different email or phone.", "error")
            return RedirectResponse("/admin/team", 303)
        pw = temp_password()
        cur = c.execute("INSERT INTO users(role,name,email,phone,password_hash,must_change_pw) VALUES(?,?,?,?,?,1)",
                        (role, name, email or None, phone or None, hash_pw(pw)))
        D.audit(c, u["id"], "added team account", "user", cur.lastrowid, f"{name} as {role}")
    request.session["staff_login"] = {"name": name, "login": email or U.show_phone(phone), "password": pw}
    flash(request, f"{name} can now sign in. Share the temporary password privately.")
    return RedirectResponse("/admin/team", 303)


@router.post("/team/{sid}")
async def update_staff(request: Request, sid: int, u=Depends(require("owner"))):
    f = await request.form()
    action = f.get("action")
    with D.tx() as c:
        x = c.execute("SELECT * FROM users WHERE id=? AND role!='member'", (sid,)).fetchone()
        if not x:
            raise HTTPException(404, "Team account not found.")
        if action == "role" and f.get("role") in STAFF_ROLES:
            if x["role"] == "owner" and f.get("role") != "owner" and _owners(c) <= 1:
                flash(request, "There must always be at least one owner.", "error")
            else:
                c.execute("UPDATE users SET role=? WHERE id=?", (f.get("role"), sid))
                D.audit(c, u["id"], "changed role", "user", sid, f"{x['role']} → {f.get('role')}")
                flash(request, f"{x['name']} is now a {f.get('role')}.")
        elif action == "toggle":
            if sid == u["id"]:
                flash(request, "You can't disable your own account.", "error")
            elif not x["active"] and _active_staff(c) >= config.MAX_STAFF:
                flash(request, f"Only {config.MAX_STAFF} team accounts can be active at once.", "error")
            elif x["active"] and x["role"] == "owner" and _owners(c) <= 1:
                flash(request, "There must always be at least one owner.", "error")
            else:
                c.execute("UPDATE users SET active=1-active, session_ver=session_ver+1 WHERE id=?", (sid,))
                D.audit(c, u["id"], "enabled account" if not x["active"] else "disabled account", "user", sid, x["name"])
                flash(request, f"{x['name']} {'enabled' if not x['active'] else 'disabled and signed out'}.")
        elif action == "reset":
            pw = temp_password()
            c.execute("UPDATE users SET password_hash=?, must_change_pw=1, session_ver=session_ver+1 WHERE id=?",
                      (hash_pw(pw), sid))
            D.audit(c, u["id"], "reset team password", "user", sid, x["name"])
            request.session["staff_login"] = {"name": x["name"], "login": x["email"] or U.show_phone(x["phone"]),
                                              "password": pw}
            flash(request, f"New temporary password created for {x['name']}.")
    return RedirectResponse("/admin/team", 303)


@router.get("/activity", response_class=HTMLResponse)
def activity(request: Request, page: int = 1, u=Depends(require("owner"))):
    page = max(1, page)
    with D.tx() as c:
        rows = c.execute("SELECT a.*, u.name FROM audit a LEFT JOIN users u ON u.id=a.actor_id "
                         "ORDER BY a.id DESC LIMIT 51 OFFSET ?", ((page - 1) * 50,)).fetchall()
    return render(request, "admin/activity.html", rows=rows[:50], page=page, more=len(rows) > 50)

