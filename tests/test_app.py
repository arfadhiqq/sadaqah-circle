"""End-to-end tests. Run:  pip install -r requirements-dev.txt  then  python -m pytest -q"""
import os
import re
import tempfile
from datetime import date

import pytest

_tmp = tempfile.mkdtemp()
os.environ.update(DB_PATH=os.path.join(_tmp, "test.db"), SECRET_KEY="test-secret-key-123456", WHATSAPP_MODE="off",
                  EMAIL_MODE="off")

from fastapi.testclient import TestClient  # noqa: E402

from app import db as D, messaging as M, util as U  # noqa: E402
from app.core import hash_pw  # noqa: E402
from app.main import app  # noqa: E402

MONTH = date.today().strftime("%Y-%m")


def token(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def client() -> TestClient:
    return TestClient(app, follow_redirects=True)


def login(c, who, pw):
    tok = token(c.get("/login").text)
    return c.post("/login", data={"csrf": tok, "login": who, "password": pw})


def post(c, url, data, page=None):
    tok = token(c.get(page or "/account").text)
    return c.post(url, data={"csrf": tok, **data})


@pytest.fixture(scope="module", autouse=True)
def seed():
    D.init()
    with D.tx() as c:
        c.execute("INSERT INTO users(role,name,email,password_hash) VALUES('owner','Owner One','owner@test.org',?)",
                  (hash_pw("ownerpass1"),))
        c.execute("INSERT INTO users(role,name,email,password_hash) VALUES('collector','Col Lector','col@test.org',?)",
                  (hash_pw("colpass123"),))
        c.execute("INSERT INTO users(role,name,email,password_hash) VALUES('treasurer','Tre Asurer','tre@test.org',?)",
                  (hash_pw("trepass123"),))


@pytest.fixture()
def owner():
    c = client()
    assert "Dashboard" in login(c, "owner@test.org", "ownerpass1").text
    return c


# ---------------------------------------------------------------- helpers
def test_util_parsing():
    assert U.parse_amount("1,500") == 150000
    assert U.parse_amount("1500.5") == 150050
    for bad in ("", "abc", "-5", "0", "1.234"):
        with pytest.raises(ValueError):
            U.parse_amount(bad)
    assert U.norm_phone("077 123 4567") == "94771234567"
    assert U.norm_phone("+94 77 123 4567") == "94771234567"
    assert U.norm_phone("771234567") == "94771234567"
    with pytest.raises(ValueError):
        U.norm_phone("07712")
    assert U.show_phone("94771234567") == "077 123 4567"
    assert U.amount_in_words(150050) == "Rupees one thousand five hundred and cents fifty only"
    assert U.month_add("2026-12", 1) == "2027-01" and U.month_add("2026-01", -1) == "2025-12"


def test_hijri_known_dates():
    assert U.to_hijri(date(2026, 2, 18))[:2] == (1447, 9)  # Ramadan 1447 began mid-Feb 2026
    y, m, d = U.to_hijri(date(2026, 12, 9))
    assert (y, m) == (1448, 6) and 27 <= d <= 30  # Jumada al-Akhirah 1448


def test_quiet_hours():
    from datetime import datetime
    assert M.quiet_reason(datetime(2026, 12, 11, 12, 30)) == "it is Jumu'ah time"  # a Friday
    assert M.quiet_reason(datetime(2026, 12, 10, 23, 0)) == "it is late at night"
    assert M.quiet_reason(datetime(2026, 12, 10, 10, 0)) is None


# ---------------------------------------------------------------- public & auth
def test_public_page_shows_totals_but_no_names():
    r = client().get("/")
    assert r.status_code == 200 and "of the target" in r.text
    assert "Owner One" not in r.text
    assert "Content-Security-Policy" in r.headers


def test_login_required_and_wrong_password():
    c = client()
    assert c.get("/admin").url.path == "/login"
    r = login(c, "owner@test.org", "wrong")
    assert "That sign-in didn&#39;t match" in r.text


def test_csrf_is_enforced(owner):
    r = owner.post("/admin/expense", data={"title": "x", "amount": "10", "spent_on": date.today().isoformat()})
    assert r.status_code == 400 and "expired" in r.text


def test_every_staff_page_renders(owner):
    for url in ["/admin", "/admin/members", "/admin/members/new", "/admin/collection", "/admin/money",
                "/admin/reports", "/admin/reminders", "/admin/settings", "/admin/team", "/admin/activity",
                "/admin/members/import", "/account", "/", f"/admin/collection?month={MONTH}&show=pending",
                "/admin?month=2025-01", "/admin/money?type=expense&q=x"]:
        r = owner.get(url)
        assert r.status_code == 200, url
    assert owner.get("/admin/nope").status_code == 404


# ---------------------------------------------------------------- the main flow
def test_member_lifecycle_collection_receipt_and_void(owner):
    page = "/admin/members/new"
    r = post(owner, page, {"name": "Rizwan Naleer", "phone": "077 555 1234", "email": "rizwan@example.com",
                           "address": "No. 4, Main Street", "area": "North", "pledge": "1000",
                           "joined_on": f"{MONTH}-01", "wa_optin": "1", "email_optin": "1"}, page)
    assert r.status_code == 200 and "Rizwan Naleer added as M-" in r.text
    temp = re.search(r'class="big-code">([^<]+)<', r.text).group(1)
    mid = int(re.search(r"/admin/members/(\d+)", str(r.url)).group(1))
    assert "wa.me/94775551234" in r.text  # send-login-details button

    # duplicate phone is rejected with a friendly message
    r = post(owner, page, {"name": "Someone Else", "phone": "0775551234", "pledge": "500"}, page)
    assert r.status_code == 400 and "already uses this phone" in r.text

    # appears as pending with a WhatsApp reminder link
    r = owner.get(f"/admin/collection?month={MONTH}")
    assert "Rizwan Naleer" in r.text and "Not yet received" in r.text and "wa.me/94775551234?text=" in r.text

    # record a part payment, then the rest
    coll = f"/admin/collection?month={MONTH}"
    r = post(owner, "/admin/collection/record", {"user_id": mid, "for_month": MONTH, "amount": "400", "method": "cash"}, coll)
    assert "Received Rs 400.00 from Rizwan Naleer" in r.text and "Part received" in r.text
    # a double tap is ignored
    r = post(owner, "/admin/collection/record", {"user_id": mid, "for_month": MONTH, "amount": "400", "method": "cash"}, coll)
    assert "already saved a moment ago" in r.text
    r = post(owner, "/admin/collection/record", {"user_id": mid, "for_month": MONTH, "amount": "600", "method": "bank"}, coll)
    assert "JazakAllahu khairan" in r.text
    did = int(re.search(r"/receipts/(\d+)", r.text).group(1))

    # receipt
    r = owner.get(f"/receipts/{did}")
    assert r.status_code == 200 and "SC-" in r.text and "Rupees six hundred only" in r.text and "AH" in r.text

    # member signs in with the temporary password and must change it
    m = client()
    r = login(m, "0775551234", temp)
    assert "Choose your own" in r.text or "temporary password" in r.text
    assert m.get("/me").url.path == "/account"
    r = post(m, "/account/password", {"current": temp, "new": "my new pass 1", "again": "my new pass 1"})
    assert "Password changed" in r.text and "Rs 1,000" in r.text
    assert m.get(f"/receipts/{did}").status_code == 200
    assert m.get("/admin").status_code == 403  # members never see admin pages
    assert m.get("/admin/export/donations.csv").status_code == 403

    # void the first part payment with a reason; totals drop, record stays
    first = did - 1
    r = post(owner, "/admin/void", {"type": "income", "id": first, "reason": "short", "next": coll}, coll)
    assert "Entry voided" in r.text and "Part received" in r.text
    r = post(owner, "/admin/void", {"type": "income", "id": first, "reason": "again", "next": coll}, coll)
    assert "already voided" in r.text
    assert "VOID" in owner.get(f"/receipts/{first}").text
    assert "voided income" in owner.get("/admin/activity").text


def test_income_expense_edit_reports_and_exports(owner):
    money = "/admin/money"
    today = date.today().isoformat()
    r = post(owner, "/admin/income", {"kind": "one_time", "user_id": "", "donor_name": "", "amount": "250000",
                                      "paid_on": today, "method": "bank", "reference": "TT1"}, money)
    assert "Income of Rs 250,000.00 saved" in r.text and "Anonymous" in r.text
    r = post(owner, "/admin/expense", {"title": "Cement 50 bags", "category": "Materials", "amount": "95,000",
                                       "spent_on": today, "paid_to": "Hardware Ltd"}, money)
    assert "Expense of Rs 95,000.00 saved" in r.text and "Cement 50 bags" in r.text
    with D.tx() as c:
        eid = c.execute("SELECT id FROM expenses WHERE title='Cement 50 bags'").fetchone()[0]
    edit = f"/admin/money/expense/{eid}/edit"
    assert owner.get(edit).status_code == 200
    r = post(owner, edit, {"title": "Cement 50 bags", "category": "Materials", "amount": "96000", "spent_on": today}, edit)
    assert "Entry updated" in r.text and "96,000.00" in r.text
    assert "95000" in owner.get("/admin/activity").text or "95,000" in owner.get("/admin/activity").text
    # bad amount gives a clear message, nothing saved
    r = post(owner, "/admin/expense", {"title": "Oops", "amount": "12abc", "spent_on": today}, money)
    assert "Enter the amount as a number" in r.text

    r = owner.get(f"/admin/reports?month={MONTH}")
    assert r.status_code == 200 and "Closing balance" in r.text and "Materials" in r.text
    for what in ("donations", "expenses", "members"):
        r = owner.get(f"/admin/export/{what}.csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "Cement 50 bags" in owner.get("/admin/export/expenses.csv").text


def test_import_is_all_or_nothing(owner):
    page = "/admin/members/import"
    good = "name,phone,email,area,monthly_pledge\nAmeer Ali,0711111111,,South,500\nZainab Haleem,0722222222,,South,\n"
    bad = "name,phone\nNo Problem,0733333333\nDup Phone,0733333333\nShort Number,07123\n,\n"
    tok = token(owner.get(page).text)
    r = owner.post(page, data={"csrf": tok}, files={"file": ("bad.csv", bad.encode(), "text/csv")})
    assert r.status_code == 400 and "Nothing was imported" in r.text and "2 rows need" in r.text
    assert "No members match" in owner.get("/admin/members?q=No+Problem").text
    tok = token(owner.get(page).text)
    r = owner.post(page, data={"csrf": tok}, files={"file": ("m.csv", good.encode("utf-8-sig"), "text/csv")})
    assert "2 members imported" in r.text
    r = owner.get(page.replace("/import", "") + "?q=Zainab")
    assert "Zainab Haleem" in r.text and "Rs 1,000.00" in r.text  # empty pledge → default
    tok = token(owner.get(page).text)
    r = owner.post(page, data={"csrf": tok}, files={"file": ("again.csv", good.encode(), "text/csv")})
    assert "already uses this phone" in r.text


def test_reminders_log_and_unconfigured_bulk(owner):
    page = f"/admin/reminders?month={MONTH}"
    r = owner.get(page)
    assert "Ameer Ali" in r.text and "wa.me/94711111111" in r.text
    with D.tx() as c:
        mid = c.execute("SELECT id FROM users WHERE name='Ameer Ali'").fetchone()[0]
    tok = token(r.text)
    r = owner.post(f"/admin/reminders/log/{mid}?month={MONTH}", headers={"X-CSRF-Token": tok})
    assert r.status_code == 204
    assert "1× this month" in owner.get(page).text
    r = post(owner, "/admin/reminders/send", {"month": MONTH, "channel": "whatsapp_api"}, page)
    assert "not set up yet" in r.text


def test_roles_and_team_limit(owner):
    col = client()
    login(col, "col@test.org", "colpass123")
    assert col.get("/admin/collection").status_code == 200
    assert col.get("/admin/money").status_code == 403
    assert col.get("/admin/settings").status_code == 403
    assert "Income &amp; Expense" not in col.get("/admin").text
    tre = client()
    login(tre, "tre@test.org", "trepass123")
    assert tre.get("/admin/money").status_code == 200 and tre.get("/admin/team").status_code == 403

    # fill the team up to the limit (3 exist), then one more is refused
    for i in range(6):
        r = post(owner, "/admin/team", {"name": f"Helper {i}", "email": f"h{i}@test.org", "role": "collector"}, "/admin/team")
        assert "can now sign in" in r.text
    r = post(owner, "/admin/team", {"name": "Tenth", "email": "ten@test.org", "role": "collector"}, "/admin/team")
    assert "the most allowed" in r.text

    # disabling an account signs it out immediately
    with D.tx() as c:
        cid = c.execute("SELECT id FROM users WHERE email='col@test.org'").fetchone()[0]
    post(owner, f"/admin/team/{cid}", {"action": "toggle"}, "/admin/team")
    assert col.get("/admin").url.path == "/login"
    # the last owner can't be demoted
    with D.tx() as c:
        oid = c.execute("SELECT id FROM users WHERE email='owner@test.org'").fetchone()[0]
    r = post(owner, f"/admin/team/{oid}", {"action": "role", "role": "collector"}, "/admin/team")
    assert "at least one owner" in r.text


def test_settings_update_public_page(owner):
    r = post(owner, "/admin/settings", {"org_name": "Sadaqah Circle", "masjid_name": "Masjid Noor",
                                        "project_name": "Masjid Noor Building Project", "target": "1000000",
                                        "opening": "0", "monthly": "1000", "how_to_give": "Give to a collector.",
                                        "bank_details": "BOC Negombo 123", "contact_phone": "077 000 0000",
                                        "hijri_adjust": "1", "wa_cost_usd": "0.002", "usd_lkr": "300"}, "/admin/settings")
    assert "Settings saved" in r.text
    r = client().get("/")
    assert "BOC Negombo 123" in r.text and "Rs 1,000,000" in r.text and "%" in r.text


def test_bulk_whatsapp_api_when_configured(owner, monkeypatch):
    """Simulates a configured WhatsApp Business account without calling Meta."""
    from app import admin_messages, config
    sent = []
    monkeypatch.setattr(config, "WHATSAPP_MODE", "cloud")
    monkeypatch.setattr(config, "WA_PHONE_NUMBER_ID", "123")
    monkeypatch.setattr(config, "WA_ACCESS_TOKEN", "tok")
    monkeypatch.setattr(M, "_send_whatsapp_api", lambda phone, params: sent.append((phone, params)))
    monkeypatch.setattr(M._time, "sleep", lambda s: None)
    monkeypatch.setattr(admin_messages.M, "quiet_reason", lambda dt: None)
    page = f"/admin/reminders?month={MONTH}"
    r = post(owner, "/admin/reminders/send", {"month": MONTH, "channel": "whatsapp_api"}, page)
    assert "are being sent" in r.text and sent
    assert all(p.startswith("94") and len(params) == 3 for p, params in sent)
    # same day again: nobody is messaged twice
    r = post(owner, "/admin/reminders/send", {"month": MONTH, "channel": "whatsapp_api"}, page)
    assert "already reminded today" in r.text
