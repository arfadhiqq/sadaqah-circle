"""Helper commands.

  python manage.py setup        first-time setup: creates .env with a secret key, the database and the owner account
  python manage.py demo         adds sample members and payments so you can try every screen
  python manage.py reset-owner  sets a new password for an owner account (if you are locked out)
  python manage.py backup       copies the database into the backups folder
  python manage.py host-demo    writes .env for a free online demo (PythonAnywhere) and loads sample data
"""
import getpass
import secrets
import sys
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
ENV = BASE / ".env"


def ensure_env():
    if ENV.exists():
        return
    example = (BASE / ".env.example").read_text(encoding="utf-8")
    ENV.write_text(example.replace("SECRET_KEY=change-me", "SECRET_KEY=" + secrets.token_hex(32)), encoding="utf-8")
    print("Created .env with a new secret key.")


def ask(prompt, default=""):
    v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    return v or default


def ask_password():
    from app.core import password_problem

    while True:
        pw = getpass.getpass("Password (at least 8 characters, nothing shows while typing): ")
        problem = password_problem(pw)
        if problem:
            print("  " + problem)
            continue
        if getpass.getpass("Type it again: ") != pw:
            print("  The two passwords didn't match. Try again.")
            continue
        return pw


def setup(args):
    ensure_env()
    from app import db as D
    from app import util as U
    from app.core import hash_pw

    D.init()
    with D.tx() as c:
        if c.execute("SELECT 1 FROM users WHERE role='owner' AND active=1").fetchone():
            print("Setup already done (owner account exists).")
            return
    if "--name" in args:  # non-interactive: --name X --email Y --password Z
        get = lambda k: args[args.index(k) + 1]
        name, email, pw = get("--name"), get("--email"), get("--password")
    else:
        print("\nCreate the owner account (the person responsible for the system).")
        name = ask("Your name")
        while True:
            try:
                email = U.clean_email(ask("Your email (used to sign in)"))
                if email:
                    break
            except ValueError as e:
                print("  " + str(e))
        pw = ask_password()
    with D.tx() as c:
        c.execute("INSERT INTO users(role,name,email,password_hash) VALUES('owner',?,?,?)", (name, email.lower(), hash_pw(pw)))
        D.audit(c, None, "created owner account", "user", None, name)
    print(f"\nDone. Sign in with {email} at http://127.0.0.1:8000/login")


def demo(_args):
    from app.demo import add_sample_data

    n = add_sample_data()
    print(f"Added {n} demo members (sign in with 0770000001 / member123) and sample payments." if n
          else "Members already exist - demo data not added.")


def reset_owner(_args):
    from app import db as D
    from app.core import hash_pw

    D.init()
    with D.tx() as c:
        owners = c.execute("SELECT id, name, email FROM users WHERE role='owner'").fetchall()
    if not owners:
        print("No owner account yet - run: python manage.py setup")
        return
    for o in owners:
        print(f"  {o['id']}: {o['name']} <{o['email']}>")
    oid = int(ask("Number of the owner to reset", str(owners[0]["id"])))
    pw = ask_password()
    with D.tx() as c:
        c.execute("UPDATE users SET password_hash=?, active=1, must_change_pw=0, session_ver=session_ver+1 "
                  "WHERE id=? AND role='owner'", (hash_pw(pw), oid))
        D.audit(c, None, "owner password reset from the server", "user", oid)
    print("Password changed.")


def backup(_args):
    from app import db as D

    D.init()
    dest = BASE / "backups"
    dest.mkdir(exist_ok=True)
    target = dest / f"sadaqah-{date.today().isoformat()}.db"
    src = D.connect()
    out = __import__("sqlite3").connect(target)
    with out:
        src.backup(out)  # safe while the site is running
    src.close()
    out.close()
    print(f"Backup saved to {target}  (copy it to Google Drive or a USB stick)")


def host_demo(_args):
    """For a free online demo: secret key, demo mode, HTTPS and the shared committee password."""
    from app.core import password_problem

    print("\nChoose the password the committee will use to sign in (they all share it).")
    while True:
        pw = input("Committee password (8+ characters, shown as you type): ").strip()
        problem = password_problem(pw)
        if not problem:
            break
        print("  " + problem)
    email = input("Committee sign-in email [committee@demo.lk]: ").strip().lower() or "committee@demo.lk"
    ENV.write_text("\n".join([
        "SECRET_KEY=" + secrets.token_hex(32),
        "TIMEZONE=Asia/Colombo",
        "HTTPS_ONLY=1",
        "TRUST_PROXY=1",
        "DEMO_MODE=1",
        "DEMO_LOGIN_EMAIL=" + email,
        "DEMO_LOGIN_PASSWORD=" + pw,
        "WHATSAPP_MODE=off",
        "EMAIL_MODE=off",
        "",
    ]), encoding="utf-8")
    import os
    os.environ.update(DEMO_MODE="1", DEMO_LOGIN_EMAIL=email, DEMO_LOGIN_PASSWORD=pw)
    from app import demo as demo_mod
    from app import config

    config.DEMO_MODE, config.DEMO_LOGIN_EMAIL, config.DEMO_LOGIN_PASSWORD = True, email, pw
    demo_mod.ensure_demo()
    print(f"\nDone. .env written and sample data loaded.\nCommittee login: {email} / {pw}\n"
          "Now finish the Web tab steps and press Reload.")


COMMANDS = {"setup": setup, "demo": demo, "reset-owner": reset_owner, "backup": backup, "host-demo": host_demo}

if __name__ == "__main__":
    sys.path.insert(0, str(BASE))
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    if cmd not in ("setup", "host-demo"):
        ensure_env()
    COMMANDS[cmd](sys.argv[2:])
