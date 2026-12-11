"""Staff pages: dashboard, collection, income & expense, reports, CSV exports."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import config, db as D, messaging as M, queries as Q, util as U
from .core import EXPENSE_CATEGORIES, METHODS, flash, render, require

router = APIRouter(prefix="/admin")


def back(url):
    return RedirectResponse(url, 303)


# ---------------------------------------------------------------- dashboard
@router.get("", response_class=HTMLResponse)
def dashboard(request: Request, month: str = "", u=Depends(require("collector"))):
    m = U.parse_month(month)
    with D.tx() as c:
        s = D.settings(c)
        t = Q.totals(c, s)
        inc, exp = Q.month_flow(c, m)
        rows = Q.month_rows(c, m)
        ms = Q.month_summary(rows)
        bars, top = Q.year_bars(c, m)
        members = c.execute("SELECT COUNT(*) FROM users WHERE role='member' AND active=1").fetchone()[0]
        recent = c.execute(
            """SELECT 'income' AS type, d.id, d.paid_on AS dt, COALESCE(CASE WHEN m.anonymous=1 THEN 'Anonymous member ('||m.code||')' ELSE m.name END, d.donor_name, 'Anonymous') AS who,
                      d.amount AS amount, d.created_at AS created_at FROM donations d LEFT JOIN users m ON m.id=d.user_id WHERE d.voided=0
               UNION ALL SELECT 'expense', id, spent_on, title, amount, created_at FROM expenses WHERE voided=0
               ORDER BY created_at DESC, id DESC LIMIT 6""").fetchall()
    months = [U.month_add(config.today().strftime("%Y-%m"), -i) for i in range(0, 18)]
    return render(request, "admin/dashboard.html", m=m, t=t, inc=inc, exp=exp, ms=ms, bars=bars, top=top,
                  members=members, recent=recent, months=months)


# ---------------------------------------------------------------- collection
@router.get("/collection", response_class=HTMLResponse)
def collection(request: Request, month: str = "", show: str = "all", q: str = "", area: str = "",
               u=Depends(require("collector"))):
    m = U.parse_month(month)
    with D.tx() as c:
        s = D.settings(c)
        rows = Q.month_rows(c, m)
        areas = Q.areas(c)
    ms = Q.month_summary(rows)
    for r in rows:  # one-tap WhatsApp reminder for anyone still pending
        r["wa"] = ""
        if r["status"] != "received" and r["phone"] and r["wa_optin"]:
            r["wa"] = M.wa_link(r["phone"], M.fill(
                s["reminder_text"], name=r["name"], amount=U.money(r["left"]), month=U.month_label(m),
                org=s["org_name"], project=s["project_name"], masjid=s["masjid_name"]))
    if show in ("pending", "received"):
        rows = [r for r in rows if (r["status"] == "received") == (show == "received")]
    if area:
        rows = [r for r in rows if (r["area"] or "") == area]
    if q.strip():
        k = q.strip().lower()
        rows = [r for r in rows if k in f"{r['name']} {r['code']} {r['phone'] or ''} {r['address'] or ''}".lower()]
    months = [U.month_add(config.today().strftime("%Y-%m"), -i) for i in range(0, 18)]
    return render(request, "admin/collection.html", m=m, rows=rows, ms=ms, show=show, q=q, area=area,
                  areas=areas, months=months)


@router.post("/collection/record")
async def record_collection(request: Request, u=Depends(require("collector"))):
    f = await request.form()
    m = U.parse_month(f.get("for_month"))
    url = f"/admin/collection?month={m}&show={f.get('show', 'all')}"
    try:
        uid = int(f.get("user_id", 0))
        amount = U.parse_amount(f.get("amount"))
        paid_on = U.parse_date(f.get("paid_on") or config.today().isoformat(), "payment date").isoformat()
        method = f.get("method") if f.get("method") in METHODS else "cash"
    except ValueError as e:
        flash(request, str(e), "error")
        return back(url)
    with D.tx() as c:
        mem = c.execute("SELECT * FROM users WHERE id=? AND role='member'", (uid,)).fetchone()
        if not mem:
            raise HTTPException(404, "Member not found.")
        if Q.recent_duplicate(c, uid, m, amount):
            flash(request, f"That payment from {mem['name']} was already saved a moment ago.", "info")
            return back(url)
        did, receipt = Q.add_donation(c, user_id=uid, donor_name=None, amount=amount, paid_on=paid_on, for_month=m,
                                      kind="monthly", method=method, reference=str(f.get("reference", ""))[:80],
                                      note=None, actor_id=u["id"])
        D.audit(c, u["id"], "recorded collection", "donation", did, f"{mem['name']} {U.money(amount)} for {m}")
    flash(request, f"Received {U.money(amount)} from {mem['name']} for {U.month_label(m)}. Receipt {receipt}.",
          "ok", f"/receipts/{did}", "View receipt")
    return back(url)


# ---------------------------------------------------------------- income & expense
@router.get("/money", response_class=HTMLResponse)
def money(request: Request, month: str = "", type: str = "all", q: str = "", u=Depends(require("treasurer"))):
    m = U.parse_month(month)
    with D.tx() as c:
        rows = c.execute(
            """SELECT 'income' AS type, d.id AS id, d.paid_on AS dt, d.receipt_no AS ref, d.kind, d.method, d.note,
                      d.for_month, COALESCE(CASE WHEN m.anonymous=1 THEN 'Anonymous member ('||m.code||')' ELSE m.name END, d.donor_name, 'Anonymous') AS who, d.amount, r.name AS by_name
               FROM donations d LEFT JOIN users m ON m.id=d.user_id LEFT JOIN users r ON r.id=d.created_by
               WHERE d.voided=0 AND substr(d.paid_on,1,7)=?
               UNION ALL
               SELECT 'expense', e.id, e.spent_on, e.reference, e.category, '', e.note, NULL, e.title, e.amount,
                      r.name FROM expenses e LEFT JOIN users r ON r.id=e.created_by
               WHERE e.voided=0 AND substr(e.spent_on,1,7)=?
               ORDER BY dt DESC, id DESC""", (m, m)).fetchall()
        people = c.execute("SELECT id, name, code FROM users WHERE role='member' AND active=1 "
                           "ORDER BY name COLLATE NOCASE").fetchall()
    inc = sum(r["amount"] for r in rows if r["type"] == "income")
    exp = sum(r["amount"] for r in rows if r["type"] == "expense")
    if type in ("income", "expense"):
        rows = [r for r in rows if r["type"] == type]
    if q.strip():
        k = q.strip().lower()
        rows = [r for r in rows if k in f"{r['who']} {r['note'] or ''} {r['ref'] or ''}".lower()]
    months = [U.month_add(config.today().strftime("%Y-%m"), -i) for i in range(0, 24)]
    return render(request, "admin/money.html", m=m, rows=rows, inc=inc, exp=exp, type=type, q=q,
                  people=people, months=months)


def _income_fields(f):
    uid = int(f.get("user_id") or 0) or None
    kind = "monthly" if f.get("kind") == "monthly" else "one_time"
    paid_on = U.parse_date(f.get("paid_on"), "date").isoformat()
    for_month = U.parse_month(f.get("for_month") or paid_on[:7]) if kind == "monthly" else None
    if kind == "monthly" and not uid:
        raise ValueError("Choose the member for a monthly pledge payment.")
    donor = None if uid else (str(f.get("donor_name", "")).strip()[:80] or "Anonymous")
    return dict(user_id=uid, donor_name=donor, amount=U.parse_amount(f.get("amount")), paid_on=paid_on,
                for_month=for_month, kind=kind, method=f.get("method") if f.get("method") in METHODS else "cash",
                reference=str(f.get("reference", "")).strip()[:80], note=str(f.get("note", "")).strip()[:300])


def _expense_fields(f):
    title = str(f.get("title", "")).strip()[:120]
    if not title:
        raise ValueError("Say what the expense was for.")
    cat = f.get("category") if f.get("category") in EXPENSE_CATEGORIES else "Other"
    return dict(title=title, category=cat, amount=U.parse_amount(f.get("amount")),
                spent_on=U.parse_date(f.get("spent_on"), "date").isoformat(),
                paid_to=str(f.get("paid_to", "")).strip()[:120], reference=str(f.get("reference", "")).strip()[:80],
                note=str(f.get("note", "")).strip()[:300])


@router.post("/income")
async def add_income(request: Request, u=Depends(require("treasurer"))):
    f = await request.form()
    try:
        v = _income_fields(f)
    except ValueError as e:
        flash(request, str(e), "error")
        return back("/admin/money")
    with D.tx() as c:
        if v["user_id"] and Q.recent_duplicate(c, v["user_id"], v["for_month"], v["amount"]):
            flash(request, "That income was already saved a moment ago.", "info")
            return back(f"/admin/money?month={v['paid_on'][:7]}")
        did, receipt = Q.add_donation(c, actor_id=u["id"], **v)
        D.audit(c, u["id"], "recorded income", "donation", did, f"{U.money(v['amount'])} {v['kind']}")
    flash(request, f"Income of {U.money(v['amount'])} saved. Receipt {receipt}.", "ok", f"/receipts/{did}", "View receipt")
    return back(f"/admin/money?month={v['paid_on'][:7]}")


@router.post("/expense")
async def add_expense(request: Request, u=Depends(require("treasurer"))):
    f = await request.form()
    try:
        v = _expense_fields(f)
    except ValueError as e:
        flash(request, str(e), "error")
        return back("/admin/money")
    with D.tx() as c:
        cur = c.execute("INSERT INTO expenses(title,category,amount,spent_on,paid_to,reference,note,created_by) "
                        "VALUES(:title,:category,:amount,:spent_on,:paid_to,:reference,:note,:by)", {**v, "by": u["id"]})
        D.audit(c, u["id"], "recorded expense", "expense", cur.lastrowid, f"{v['title']} {U.money(v['amount'])}")
    flash(request, f"Expense of {U.money(v['amount'])} saved.")
    return back(f"/admin/money?month={v['spent_on'][:7]}")


@router.get("/money/{kind}/{eid}/edit", response_class=HTMLResponse)
def edit_entry(request: Request, kind: str, eid: int, u=Depends(require("treasurer"))):
    if kind not in ("income", "expense"):
        raise HTTPException(404, "Entry not found.")
    with D.tx() as c:
        table = "donations" if kind == "income" else "expenses"
        e = c.execute(f"SELECT * FROM {table} WHERE id=? AND voided=0", (eid,)).fetchone()
        people = c.execute("SELECT id, name, code FROM users WHERE role='member' ORDER BY name COLLATE NOCASE").fetchall()
    if not e:
        raise HTTPException(404, "Entry not found, or it was voided.")
    return render(request, "admin/entry_edit.html", kind=kind, e=e, people=people)


@router.post("/money/{kind}/{eid}/edit")
async def save_entry(request: Request, kind: str, eid: int, u=Depends(require("treasurer"))):
    f = await request.form()
    try:
        v = _income_fields(f) if kind == "income" else _expense_fields(f)
    except ValueError as e:
        flash(request, str(e), "error")
        return back(f"/admin/money/{kind}/{eid}/edit")
    with D.tx() as c:
        table = "donations" if kind == "income" else "expenses"
        old = c.execute(f"SELECT * FROM {table} WHERE id=? AND voided=0", (eid,)).fetchone()
        if not old:
            raise HTTPException(404, "Entry not found, or it was voided.")
        sets = ", ".join(f"{k}=:{k}" for k in v)
        c.execute(f"UPDATE {table} SET {sets}, updated_at=CURRENT_TIMESTAMP WHERE id=:id", {**v, "id": eid})
        changes = [f"{k}: {old[k]} → {v[k]}" for k in v if str(old[k] or "") != str(v[k] or "")]
        D.audit(c, u["id"], f"edited {kind}", table[:-1], eid, "; ".join(changes) or "no changes")
    flash(request, "Entry updated. The change is recorded in the activity log.")
    return back(f"/admin/money?month={(v.get('paid_on') or v.get('spent_on'))[:7]}")


@router.post("/void")
async def void_entry(request: Request, u=Depends(require("treasurer"))):
    f = await request.form()
    kind, reason = f.get("type"), str(f.get("reason", "")).strip()[:200]
    nxt = str(f.get("next") or "/admin/money")
    if not nxt.startswith("/admin"):
        nxt = "/admin/money"
    if kind not in ("income", "expense"):
        raise HTTPException(400, "Unknown entry type.")
    if len(reason) < 3:
        flash(request, "Give a short reason for voiding (for example: entered twice).", "error")
        return back(nxt)
    table = "donations" if kind == "income" else "expenses"
    with D.tx() as c:
        n = c.execute(f"UPDATE {table} SET voided=1, void_reason=?, voided_by=?, voided_at=CURRENT_TIMESTAMP "
                      f"WHERE id=? AND voided=0", (reason, u["id"], int(f.get("id", 0)))).rowcount
        if n:
            D.audit(c, u["id"], f"voided {kind}", table[:-1], int(f.get("id", 0)), reason)
    flash(request, "Entry voided. It no longer counts in totals but stays in the records." if n
          else "That entry was already voided.", "ok" if n else "info")
    return back(nxt)


# ---------------------------------------------------------------- reports
@router.get("/reports", response_class=HTMLResponse)
def reports(request: Request, month: str = "", u=Depends(require("treasurer"))):
    m = U.parse_month(month)
    start = f"{m}-01"
    with D.tx() as c:
        s = D.settings(c)
        opening = int(s.get("opening_raised") or 0) + \
            c.execute("SELECT COALESCE(SUM(amount),0) FROM donations WHERE voided=0 AND paid_on<?", (start,)).fetchone()[0] - \
            c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE voided=0 AND spent_on<?", (start,)).fetchone()[0]
        inc_kind = c.execute("SELECT kind, method, COUNT(*) n, SUM(amount) total FROM donations WHERE voided=0 "
                             "AND substr(paid_on,1,7)=? GROUP BY kind, method ORDER BY kind, method", (m,)).fetchall()
        exp_cat = c.execute("SELECT category, COUNT(*) n, SUM(amount) total FROM expenses WHERE voided=0 "
                            "AND substr(spent_on,1,7)=? GROUP BY category ORDER BY total DESC", (m,)).fetchall()
        expenses = c.execute("SELECT * FROM expenses WHERE voided=0 AND substr(spent_on,1,7)=? ORDER BY spent_on",
                             (m,)).fetchall()
        rows = Q.month_rows(c, m)
        year = m[:4]
        months = [f"{year}-{i:02d}" for i in range(1, 13)]
        by_month = []
        for k in months:
            i, e = Q.month_flow(c, k)
            by_month.append((k, i, e))
        t = Q.totals(c, s)
        voided = c.execute("SELECT COUNT(*) FROM donations WHERE voided=1 AND substr(paid_on,1,7)=?", (m,)).fetchone()[0] + \
            c.execute("SELECT COUNT(*) FROM expenses WHERE voided=1 AND substr(spent_on,1,7)=?", (m,)).fetchone()[0]
    inc = sum(r["total"] for r in inc_kind)
    exp = sum(r["total"] for r in exp_cat)
    pick = [U.month_add(config.today().strftime("%Y-%m"), -i) for i in range(0, 24)]
    return render(request, "admin/reports.html", m=m, opening=opening, inc=inc, exp=exp, inc_kind=inc_kind,
                  exp_cat=exp_cat, expenses=expenses, ms=Q.month_summary(rows), by_month=by_month, year=year,
                  t=t, voided=voided, months=pick)


def _csv(name: str, header: list[str], rows) -> Response:
    buf = io.StringIO()
    buf.write("\ufeff")  # lets Excel show Tamil/Sinhala names correctly
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/export/{what}.csv")
def export(request: Request, what: str, u=Depends(require("treasurer"))):
    stamp = config.today().isoformat()
    with D.tx() as c:
        D.audit(c, u["id"], f"exported {what}")
        if what == "donations":
            rows = c.execute(
                """SELECT d.receipt_no, d.paid_on, m.code, COALESCE(m.name, d.donor_name), d.kind, d.for_month,
                          d.method, d.reference, printf('%.2f', d.amount/100.0), d.note, r.name,
                          CASE d.voided WHEN 1 THEN 'VOID: '||COALESCE(d.void_reason,'') ELSE '' END
                   FROM donations d LEFT JOIN users m ON m.id=d.user_id LEFT JOIN users r ON r.id=d.created_by
                   ORDER BY d.paid_on, d.id""").fetchall()
            return _csv(f"donations-{stamp}.csv", ["receipt", "date", "member_code", "name", "type", "for_month",
                        "method", "reference", "amount_rs", "note", "recorded_by", "voided"], rows)
        if what == "expenses":
            rows = c.execute(
                """SELECT e.spent_on, e.category, e.title, e.paid_to, e.reference, printf('%.2f', e.amount/100.0),
                          e.note, r.name, CASE e.voided WHEN 1 THEN 'VOID: '||COALESCE(e.void_reason,'') ELSE '' END
                   FROM expenses e LEFT JOIN users r ON r.id=e.created_by ORDER BY e.spent_on, e.id""").fetchall()
            return _csv(f"expenses-{stamp}.csv", ["date", "category", "description", "paid_to", "reference",
                        "amount_rs", "note", "recorded_by", "voided"], rows)
        if what == "members":
            rows = c.execute(
                """SELECT code, name, phone, email, address, area, printf('%.2f', pledge/100.0), joined_on,
                          CASE active WHEN 1 THEN 'active' ELSE 'inactive' END,
                          CASE wa_optin WHEN 1 THEN 'yes' ELSE 'no' END, CASE email_optin WHEN 1 THEN 'yes' ELSE 'no' END
                   FROM users WHERE role='member' ORDER BY name COLLATE NOCASE""").fetchall()
            return _csv(f"members-{stamp}.csv", ["code", "name", "phone", "email", "address", "area",
                        "monthly_pledge", "joined_on", "status", "whatsapp", "email_ok"], rows)
    raise HTTPException(404, "Unknown export.")
