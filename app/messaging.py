"""Reminders by WhatsApp and email.

Three ways to send, from cheapest to most automatic:
  1. WhatsApp click-to-chat (wa.me link) - free, works today. An admin taps a button, WhatsApp opens
     with the message typed in, and they press send from their own phone.
  2. WhatsApp Business Cloud API - automatic bulk sending. Needs a verified Meta business account and
     an approved *utility* template. Turn on with WHATSAPP_MODE=cloud in .env.
  3. Email over SMTP (Brevo, Amazon SES, Resend, Gmail...). Turn on with EMAIL_MODE=smtp in .env.
"""
import json
import smtplib
import time as _time
from datetime import datetime, time
from email.message import EmailMessage
from urllib.parse import quote

from . import config, db as D


def wa_link(phone: str, text: str) -> str:
    return f"https://wa.me/{phone}?text={quote(text)}"


def fill(template: str, **vals) -> str:
    out = template
    for k, v in vals.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def quiet_reason(dt: datetime) -> str | None:
    """Don't disturb people during Jumu'ah or at night."""
    t = dt.time()
    if dt.weekday() == 4 and time(11, 45) <= t < time(14, 0):
        return "it is Jumu'ah time"
    if t >= time(21, 30) or t < time(7, 0):
        return "it is late at night"
    return None


def whatsapp_ready() -> bool:
    return config.WHATSAPP_MODE == "cloud" and bool(config.WA_PHONE_NUMBER_ID and config.WA_ACCESS_TOKEN)


def email_ready() -> bool:
    return config.EMAIL_MODE == "smtp" and bool(config.SMTP_HOST and config.EMAIL_FROM)


def _send_whatsapp_api(phone: str, params: list[str]):
    import httpx

    # Business-initiated messages must use a template that Meta has approved (category: Utility).
    payload = {
        "messaging_product": "whatsapp", "to": phone, "type": "template",
        "template": {
            "name": config.WA_TEMPLATE_NAME, "language": {"code": config.WA_TEMPLATE_LANG},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}],
        },
    }
    r = httpx.post(f"https://graph.facebook.com/v21.0/{config.WA_PHONE_NUMBER_ID}/messages",
                   json=payload, headers={"Authorization": f"Bearer {config.WA_ACCESS_TOKEN}"}, timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f"WhatsApp API {r.status_code}: {r.text[:200]}")


def _send_email(to: str, subject: str, body: str):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = config.EMAIL_FROM, to, subject
    m.set_content(body)
    if config.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
            s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(m)
    else:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
            s.starttls()
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(m)


def deliver_queued(ids: list[int], subject: str = "Sadaqah Circle reminder"):
    """Runs in the background after the page returns."""
    for mid in ids:
        with D.tx() as c:
            m = c.execute("SELECT m.*, u.phone, u.email FROM messages m JOIN users u ON u.id=m.user_id "
                          "WHERE m.id=? AND m.status='queued'", (mid,)).fetchone()
        if not m:
            continue
        status, err = "sent", ""
        try:
            if m["channel"] == "whatsapp_api":
                _send_whatsapp_api(m["phone"], json.loads(m["params"] or "[]"))
            else:
                _send_email(m["email"], subject, m["body"])
        except Exception as e:  # keep going; show the reason in the message log
            status, err = "failed", str(e)[:300]
        with D.tx() as c:
            c.execute("UPDATE messages SET status=?, error=? WHERE id=?", (status, err, mid))
        _time.sleep(0.2)  # stay well inside provider rate limits
