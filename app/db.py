"""SQLite storage. One file (data/sadaqah.db) holds everything - back it up daily."""
import sqlite3
from contextlib import contextmanager

from . import config

# All money is stored as integer cents to avoid rounding errors.
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  role TEXT NOT NULL DEFAULT 'member',          -- member | collector | treasurer | owner
  code TEXT UNIQUE,
  name TEXT NOT NULL,
  phone TEXT,                                   -- normalised, e.g. 94771234567
  email TEXT,
  address TEXT,
  area TEXT,
  pledge INTEGER NOT NULL DEFAULT 0,            -- monthly pledge in cents (0 = paused / none)
  joined_on TEXT,
  wa_optin INTEGER NOT NULL DEFAULT 1,
  email_optin INTEGER NOT NULL DEFAULT 1,
  anonymous INTEGER NOT NULL DEFAULT 0,
  notes TEXT,
  password_hash TEXT NOT NULL,
  must_change_pw INTEGER NOT NULL DEFAULT 0,
  session_ver INTEGER NOT NULL DEFAULT 1,
  active INTEGER NOT NULL DEFAULT 1,
  last_login TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS donations(
  id INTEGER PRIMARY KEY,
  receipt_no TEXT UNIQUE,
  user_id INTEGER REFERENCES users(id),
  donor_name TEXT,                              -- for gifts from non-members
  amount INTEGER NOT NULL CHECK(amount > 0),
  paid_on TEXT NOT NULL,
  for_month TEXT,                               -- YYYY-MM for monthly pledges
  kind TEXT NOT NULL DEFAULT 'monthly',         -- monthly | one_time
  method TEXT NOT NULL DEFAULT 'cash',
  reference TEXT,
  note TEXT,
  voided INTEGER NOT NULL DEFAULT 0,
  void_reason TEXT, voided_by INTEGER, voided_at TEXT,
  created_by INTEGER REFERENCES users(id),
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT);
CREATE TABLE IF NOT EXISTS expenses(
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'Construction',
  amount INTEGER NOT NULL CHECK(amount > 0),
  spent_on TEXT NOT NULL,
  paid_to TEXT, reference TEXT, note TEXT,
  voided INTEGER NOT NULL DEFAULT 0,
  void_reason TEXT, voided_by INTEGER, voided_at TEXT,
  created_by INTEGER REFERENCES users(id),
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY,
  user_id INTEGER REFERENCES users(id),
  channel TEXT NOT NULL,                        -- whatsapp_link | whatsapp_api | email
  for_month TEXT,
  body TEXT NOT NULL,
  params TEXT,                                  -- template values for the WhatsApp API
  status TEXT NOT NULL DEFAULT 'queued',        -- queued | opened | sent | failed
  error TEXT,
  sent_by INTEGER REFERENCES users(id),
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY,
  actor_id INTEGER REFERENCES users(id),
  action TEXT NOT NULL, entity TEXT, entity_id INTEGER, detail TEXT,
  at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS ix_don_user_month ON donations(user_id, for_month);
CREATE INDEX IF NOT EXISTS ix_don_paid ON donations(paid_on);
CREATE INDEX IF NOT EXISTS ix_exp_spent ON expenses(spent_on);
"""

DEFAULTS = {
    "org_name": "Sadaqah Circle",
    "masjid_name": "Masjid Noor",
    "project_name": "Masjid Noor Building Project",
    "target_amount": "2500000000",       # cents -> Rs 25,000,000 (change in Settings)
    "opening_raised": "0",               # amount raised before this system was used
    "monthly_amount": "100000",          # cents -> Rs 1,000 default pledge
    "currency": "Rs",
    "contact_phone": "",
    "how_to_give": "Hand your contribution to a Sadaqah Circle collector, or transfer to the masjid "
                   "building fund account and send the slip to a committee member.",
    "bank_details": "",
    "hijri_adjust": "0",                 # -2..+2 days to match local moon sighting
    "reminder_text": ("Assalamu alaikum {name}. A gentle reminder from the {org} for the {project}: "
                      "your pledge of {amount} for {month} has not been received yet. "
                      "If you have already given, please ignore this message. JazakAllahu khairan."),
    "wa_cost_usd": "0.0020",             # Meta utility message, Sri Lanka (Oct 2026 rate card)
    "usd_lkr": "300",
}

# Columns added after the first release - added automatically to older databases.
LATE_COLUMNS = {
    "users": {
        "area": "TEXT", "joined_on": "TEXT", "wa_optin": "INTEGER NOT NULL DEFAULT 1",
        "email_optin": "INTEGER NOT NULL DEFAULT 1", "anonymous": "INTEGER NOT NULL DEFAULT 0",
        "notes": "TEXT", "must_change_pw": "INTEGER NOT NULL DEFAULT 0",
        "session_ver": "INTEGER NOT NULL DEFAULT 1", "last_login": "TEXT",
    },
    "donations": {
        "receipt_no": "TEXT", "donor_name": "TEXT", "reference": "TEXT", "void_reason": "TEXT",
        "voided_by": "INTEGER", "voided_at": "TEXT", "updated_at": "TEXT",
    },
    "expenses": {
        "category": "TEXT NOT NULL DEFAULT 'Construction'", "paid_to": "TEXT", "reference": "TEXT",
        "void_reason": "TEXT", "voided_by": "INTEGER", "voided_at": "TEXT", "updated_at": "TEXT",
    },
    "messages": {"for_month": "TEXT", "sent_by": "INTEGER", "params": "TEXT"},
}


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(config.DB_PATH, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=15000")
    return c


@contextmanager
def tx():
    """Open a connection, commit on success, roll back on any error."""
    c = connect()
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init() -> None:
    with tx() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
        for table, cols in LATE_COLUMNS.items():
            have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, ddl in cols.items():
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        c.execute("UPDATE users SET role='owner' WHERE role='admin'")  # first-version admins
        c.execute("UPDATE users SET joined_on=substr(created_at,1,10) WHERE joined_on IS NULL")
        c.execute("UPDATE donations SET receipt_no='SC-'||substr(paid_on,1,4)||'-'||printf('%05d',id) "
                  "WHERE receipt_no IS NULL")
        for k, v in DEFAULTS.items():
            c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))


def settings(c) -> dict:
    return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM settings")}


def audit(c, actor_id, action, entity=None, entity_id=None, detail=""):
    c.execute("INSERT INTO audit(actor_id,action,entity,entity_id,detail) VALUES(?,?,?,?,?)",
              (actor_id, action, entity, entity_id, (detail or "")[:500]))
