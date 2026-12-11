"""Sample data, used by `python manage.py demo` and by DEMO_MODE on free hosting.

On free hosts such as Render the disk is wiped whenever the site sleeps or restarts,
so in DEMO_MODE the app rebuilds this data automatically every time it starts.
"""
import random
from datetime import date, timedelta

from . import config, db as D, queries as Q
from .core import hash_pw

NAMES = ["Rizwan Naleer", "Razick Rifkhan", "Abdul Cader Akram", "Aslam Nazeer", "Rushdi Nazeer", "Fazil Marikar",
         "Imran Hameed", "Nawaz Cassim", "Shafraz Ali", "Irfan Mubarak", "Hisham Farook", "Nuski Mohamed",
         "Ameer Ali", "Fathima Rizna", "Siththi Zahra", "Zainab Haleem", "Ifham Jaufer", "Rameez Rauf",
         "Safwan Sameem", "Ashraf Hussain", "Mujeeb Rahman", "Thowfeek Ismail", "Raheema Begum", "Nafla Nizar"]
MEMBER_PASSWORD = "member123"


def add_sample_data() -> int:
    """Adds sample members, payments and expenses. Returns how many members were added (0 if some exist)."""
    D.init()
    areas = ["North", "South", "Beach Road", "Station Road"]
    today = config.today()
    start = (today.replace(day=1) - timedelta(days=150)).replace(day=1)
    pw = hash_pw(MEMBER_PASSWORD)
    with D.tx() as c:
        if c.execute("SELECT COUNT(*) FROM users WHERE role='member'").fetchone()[0]:
            return 0
        owner = c.execute("SELECT id FROM users WHERE role='owner' LIMIT 1").fetchone()
        actor = owner[0] if owner else None
        rnd = random.Random(7)
        for i, n in enumerate(NAMES, 1):
            code = Q.next_member_code(c)
            pledge = rnd.choice([50000, 100000, 100000, 100000, 200000, 500000])
            uid = c.execute("""INSERT INTO users(role,code,name,phone,email,address,area,pledge,joined_on,password_hash)
                               VALUES('member',?,?,?,?,?,?,?,?,?)""",
                            (code, n, f"94770000{i:03d}", f"member{i}@example.com", f"No. {rnd.randint(1, 200)}, "
                             f"{rnd.choice(['Main Street', 'Beach Road', 'Station Road', 'Mosque Lane'])}",
                             rnd.choice(areas), pledge, start.isoformat(), pw)).lastrowid
            m = start.strftime("%Y-%m")
            while m <= today.strftime("%Y-%m"):
                if rnd.random() < (0.55 if m == today.strftime("%Y-%m") else 0.85):
                    paid = min(f"{m}-{rnd.randint(1, 28):02d}", today.isoformat())
                    Q.add_donation(c, user_id=uid, donor_name=None, amount=pledge, paid_on=paid, for_month=m,
                                   kind="monthly", method=rnd.choice(["cash", "cash", "bank"]), reference="", note="",
                                   actor_id=actor)
                y, mo = map(int, m.split("-"))
                m = f"{y + mo // 12}-{mo % 12 + 1:02d}"
        for amt, title, cat, back in [(1500000_00, "Foundation work – stage 1", "Construction", 120),
                                      (275000_00, "Cement and steel", "Materials", 75),
                                      (85000_00, "Architect – drawings", "Professional fees", 40),
                                      (1250_00, "Bank charges", "Bank charges", 10)]:
            c.execute("INSERT INTO expenses(title,category,amount,spent_on,created_by) VALUES(?,?,?,?,?)",
                      (title, cat, amt, (today - timedelta(days=back)).isoformat(), actor))
        Q.add_donation(c, user_id=None, donor_name="Well-wisher from Colombo", amount=2500000_00,
                       paid_on=(today - timedelta(days=60)).isoformat(), for_month=None, kind="one_time",
                       method="bank", reference="TT-88231", note="Building fund", actor_id=actor)
        c.execute("INSERT OR REPLACE INTO settings VALUES('opening_raised', ?)", (str(1200000_00),))
    return len(NAMES)


def ensure_demo() -> None:
    """DEMO_MODE start-up: make sure the committee login and the sample data exist."""
    if not config.DEMO_MODE:
        return
    D.init()
    with D.tx() as c:
        if not c.execute("SELECT 1 FROM users WHERE role='owner'").fetchone():
            c.execute("INSERT INTO users(role,name,email,password_hash) VALUES('owner',?,?,?)",
                      (config.DEMO_LOGIN_NAME, config.DEMO_LOGIN_EMAIL, hash_pw(config.DEMO_LOGIN_PASSWORD)))
            D.audit(c, None, "demo site started", None, None, "sample data loaded")
    add_sample_data()
