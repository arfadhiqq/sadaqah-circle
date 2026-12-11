"""Reminders: WhatsApp click-to-chat (free, works now), WhatsApp Cloud API and email (when configured)."""
import json

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import config, db as D, messaging as M, queries as Q, util as U
from .core import flash, render, require

router = APIRouter(prefix="/admin/reminders")


def _vals(s, r, m):
    return dict(name=r["name"], amount=U.money(r["left"]), month=U.month_label(m), org=s["org_name"],
                project=s["project_name"], masjid=s["masjid_name"])


@router.get("", response_class=HTMLResponse)
def reminders(request: Request, month: str = "", u=Depends(require("collector"))):
    m = U.parse_month(month)
    with D.tx() as c:
        s = D.settings(c)
        due = [r for r in Q.month_rows(c, m) if r["status"] != "received"]
        reminded = {r["user_id"]: r["n"] for r in c.execute(
            "SELECT user_id, COUNT(*) n FROM messages WHERE for_month=? AND status!='failed' GROUP BY user_id", (m,))}
        log = c.execute("""SELECT g.*, u.name, b.name AS by_name FROM messages g JOIN users u ON u.id=g.user_id
                           LEFT JOIN users b ON b.id=g.sent_by ORDER BY g.id DESC LIMIT 30""").fetchall()
    for r in due:
        r["text"] = M.fill(s["reminder_text"], **_vals(s, r, m))
        r["wa"] = M.wa_link(r["phone"], r["text"]) if r["phone"] else ""
        r["reminded"] = reminded.get(r["id"], 0)
    wa_n = sum(1 for r in due if r["phone"] and r["wa_optin"])
    em_n = sum(1 for r in due if r["email"] and r["email_optin"])
    usd = wa_n * float(s.get("wa_cost_usd") or 0)
    months = [U.month_add(config.today().strftime("%Y-%m"), -i) for i in range(0, 12)]
    return render(request, "admin/reminders.html", m=m, due=due, log=log, wa_n=wa_n, em_n=em_n, usd=usd,
                  lkr=usd * float(s.get("usd_lkr") or 0), quiet=M.quiet_reason(config.now()),
                  wa_ready=M.whatsapp_ready(), email_ready=M.email_ready(), months=months)


@router.post("/text")
async def save_text(request: Request, u=Depends(require("treasurer"))):
    f = await request.form()
    text = str(f.get("body", "")).strip()[:900]
    if len(text) < 20:
        flash(request, "The message is too short.", "error")
    else:
        with D.tx() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES('reminder_text', ?)", (text,))
            D.audit(c, u["id"], "changed reminder message")
        flash(request, "Reminder message saved.")
    return RedirectResponse(f"/admin/reminders?month={U.parse_month(f.get('month'))}", 303)


@router.post("/log/{mid}")
async def log_whatsapp(request: Request, mid: int, month: str = "", u=Depends(require("collector"))):
    """Called by the page when a WhatsApp button is tapped, so the team can see who was reminded."""
    m = U.parse_month(month)
    with D.tx() as c:
        s = D.settings(c)
        r = next((x for x in Q.month_rows(c, m) if x["id"] == mid), None)
        if not r:
            raise HTTPException(404, "Nothing is pending for this member.")
        c.execute("INSERT INTO messages(user_id,channel,for_month,body,status,sent_by) VALUES(?,?,?,?,?,?)",
                  (mid, "whatsapp_link", m, M.fill(s["reminder_text"], **_vals(s, r, m)), "opened", u["id"]))
    return Response(status_code=204)


@router.post("/send")
async def send_bulk(request: Request, bg: BackgroundTasks, u=Depends(require("collector"))):
    f = await request.form()
    m, channel = U.parse_month(f.get("month")), f.get("channel")
    back = RedirectResponse(f"/admin/reminders?month={m}", 303)
    if channel not in ("whatsapp_api", "email"):
        raise HTTPException(400, "Choose WhatsApp or email.")
    if channel == "whatsapp_api" and not M.whatsapp_ready():
        flash(request, "Automatic WhatsApp is not set up yet. Use the green WhatsApp buttons to send one by one.", "error")
        return back
    if channel == "email" and not M.email_ready():
        flash(request, "Email sending is not set up yet. See the setup guide (README) to add your email provider.", "error")
        return back
    quiet = M.quiet_reason(config.now())
    if quiet:
        flash(request, f"Reminders were not sent because {quiet}. Please try again later.", "info")
        return back
    ids = []
    with D.tx() as c:
        s = D.settings(c)
        # never message the same person twice for the same month on the same day
        today_sent = {r[0] for r in c.execute(
            "SELECT user_id FROM messages WHERE for_month=? AND channel=? AND date(created_at)=date('now') "
            "AND status!='failed'", (m, channel))}
        for r in Q.month_rows(c, m):
            if r["status"] == "received" or r["id"] in today_sent:
                continue
            if channel == "whatsapp_api" and not (r["phone"] and r["wa_optin"]):
                continue
            if channel == "email" and not (r["email"] and r["email_optin"]):
                continue
            vals = _vals(s, r, m)
            cur = c.execute("INSERT INTO messages(user_id,channel,for_month,body,params,sent_by) VALUES(?,?,?,?,?,?)",
                            (r["id"], channel, m, M.fill(s["reminder_text"], **vals),
                             json.dumps([vals["name"], vals["amount"], vals["month"]]), u["id"]))
            ids.append(cur.lastrowid)
        D.audit(c, u["id"], f"queued {len(ids)} {channel} reminders", None, None, m)
    if ids:
        bg.add_task(M.deliver_queued, ids, f"{s['org_name']}: gentle reminder for {U.month_label(m)}")
    flash(request, f"{len(ids)} reminder(s) are being sent. Refresh in a minute to see each status below."
          if ids else "Nobody needed a reminder (already received, or already reminded today).", "ok" if ids else "info")
    return back
