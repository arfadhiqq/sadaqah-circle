# Sadaqah Circle — Masjid Noor Building Project

A small website to track the Sadaqah Circle contributions for the Masjid Noor building project.
Built with **Python + FastAPI**, plain **HTML/CSS** pages, and a single **SQLite** database file.

بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ

---

## 1. What it does

| Requirement | Where it is |
|---|---|
| Track and monitor Sadaqah Circle income | **Collection** (monthly pledges, one tap per member), **Income & Expense**, **Reports** |
| 100–200 members, fewer than 10 admins | Members have their own sign-in. Team accounts are capped at **9 active** |
| Different access levels | **Owner** (everything) · **Treasurer** (money, reports, corrections, import) · **Collector** (record collections, members, reminders) · **Member** (only their own giving and receipts) |
| Public vs private | The home page `/` is public and shows **totals only**. Names and amounts are never public. All financial pages need a sign-in |
| Progress tracker | Public page: % of target as a ring and a progress bar with 25 / 50 / 75 / 100 % milestones. The dashboard shows the same |
| WhatsApp reminders | **Works today, free**: one-tap WhatsApp buttons open the chat with the reminder typed in. **Automatic bulk sending** through the Meta WhatsApp Cloud API is built in — switch it on in `.env` when the account is ready |
| Email reminders | Built in — switch on in `.env` with any SMTP provider |

Also included:

- Printable **receipts** with Hijri date and the amount in words. You can send a receipt on WhatsApp.
- A **monthly statement** for the committee, with signature lines and CSV exports for Excel.
- Members CSV **import**. It checks every row first and imports all or nothing.
- **Voiding instead of deleting**. Every edit and void needs a reason and is kept in the **activity log**.
- A guard against double taps (the same payment isn't saved twice), plus clear error messages.

### Islamic practice built into the design

- **Privacy of giving** (al-Baqarah 2:271): no names on the public page. A member can also ask to show as "Anonymous member" on shared lists.
- **Recording transactions** (al-Baqarah 2:282): every entry has a receipt number and the name of who recorded it. Nothing is ever deleted.
- **Sadaqah is voluntary**: gentle wording ("not yet received", never "defaulter"), no late fees and no interest, and a pledge can be paused (set it to 0).
- **Zakat note**: the public page asks people not to give Zakat to the building fund unless their scholars advise it.
- **Hijri dates** on receipts, statements and the dashboard. An adjustment of ±2 days in Settings lets you match local moon sighting.
- **Quiet hours**: automatic reminders don't go out at night (9:30 pm – 7 am) or during **Jumu'ah** on Fridays.
- **Design**: Bismillah, salam greetings and *JazakAllahu khairan* on receipts. Only geometric patterns and a masjid illustration are used, with no images of living beings.

---

## 2. Run it on your computer (Windows) — step by step

**Step 1 — Install Python (one time only)**
1. Go to <https://www.python.org/downloads/> and download **Python 3.12** (any 3.11+ is fine).
2. Run the installer. **Tick "Add python.exe to PATH"** at the bottom of the first screen, then click *Install Now*.

**Step 2 — Unzip the project**
Right-click `sadaqah.zip` → *Extract All…* → choose a folder, for example `Documents\sadaqah`.

**Step 3 — Start it**
Open the folder and **double-click `run.bat`**. The first time:
- it prepares the app and downloads the packages (about 1 minute, needs internet)
- it asks for **your name, email and a password**. This becomes the **Owner** account. Nothing shows on screen while you type the password; that's normal.
- your browser opens at **http://127.0.0.1:8000/login**

Keep the black window open while you use the site. To stop it, close the window or press `Ctrl + C`.
Next time, just double-click `run.bat` again.

**Step 4 (optional) — Try it with sample data**
Before adding real members, you can fill it with 24 sample members to explore every screen:
```
venv\Scripts\activate
python manage.py demo
```
A sample member can sign in with phone `077 000 0001` and password `member123`.
When you're ready for real data, stop the site and delete the `data` folder. Then run `run.bat` again; it asks for the owner account again.

**Step 5 — First things to set up (in the website)**
1. **Settings**: building target, amount already raised before this system, default monthly pledge, bank details, contact phone.
2. **Team**: add your treasurer and collectors (up to 9 accounts in total). Each gets a temporary password to share privately.
3. **Members → Import**: download the template, fill it in Excel, choose *Save As → CSV UTF-8*, and upload it. Or use *Add member* one at a time.
4. **Collection**: each month, press **Record** as money comes in. Use the green WhatsApp button for gentle reminders.

### Mac / Linux
Open Terminal in the folder and run `./run.sh` (the first time, you may need `chmod +x run.sh`).

### Manual commands (any system)
```
python -m venv venv
venv\Scripts\activate                       # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
python manage.py setup                      # creates .env, the database and the owner account
python -m uvicorn app.main:app --reload     # open http://127.0.0.1:8000
```

### Helper commands
| Command | What it does |
|---|---|
| `python manage.py setup` | First-time setup (safe to run again) |
| `python manage.py demo` | Adds sample members and payments |
| `python manage.py backup` | Saves a copy of the database to `backups\` (safe while running) |
| `python manage.py reset-owner` | New password for an owner who is locked out |
| `pip install -r requirements-dev.txt` then `python -m pytest -q` | Runs the 14 automated tests |

---

## 3. Free demo online (for the committee to explore)

### Option A: PythonAnywhere (free, no card, data is kept)
The site is at `https://YOURNAME.pythonanywhere.com`, with HTTPS included. It runs in **demo mode**: sample data, a yellow "Demo site" banner, and password changes turned off.
The free plan keeps the site running for 1 month at a time. Click **"Run until 1 month from today"** on the Web tab to extend it. PythonAnywhere emails you before it expires.

Replace `YOURNAME` with your PythonAnywhere username and `GITHUBUSER` with your GitHub username in the steps below.

1. **Sign up.** Go to <https://www.pythonanywhere.com> → *Pricing & signup* → **Create a Beginner account**. Confirm your email.
2. **Get the code.** The repository needs to be **public** for a plain clone.
   On GitHub: *Settings → General → Danger Zone → Change visibility → Public*. The code has no passwords in it.
   In PythonAnywhere, open **Consoles → Bash** and run:
   ```
   git clone https://github.com/GITHUBUSER/sadaqah-circle.git sadaqah
   cd sadaqah
   mkvirtualenv sadaqah-venv --python=python3.12
   pip install -r requirements.txt
   python manage.py host-demo
   ```
   - `host-demo` asks for the committee password, creates the secret key and loads the sample data.
   - If `python3.12` is not found, use `python3.11` and choose 3.11 in step 3 as well.
3. **Create the web app.** Go to the **Web** tab → **Add a new web app** → *Next* → **Manual configuration** (not FastAPI or Flask) → **Python 3.12** → *Next*.
4. **Fill in the Web tab:**
   - **Source code** and **Working directory:** `/home/YOURNAME/sadaqah`
   - **Virtualenv:** `/home/YOURNAME/.virtualenvs/sadaqah-venv`
   - **WSGI configuration file:** click the link, delete everything, paste this, and click **Save**:
     ```python
     import sys
     path = "/home/YOURNAME/sadaqah"
     if path not in sys.path:
         sys.path.insert(0, path)
     from app.wsgi import application
     ```
   - **Static files:** URL `/static/`, Directory `/home/YOURNAME/sadaqah/app/static`
   - **Force HTTPS:** Enabled
5. Click the green **Reload** button at the top, then open `https://YOURNAME.pythonanywhere.com`.

If anything goes wrong, open the **Error log** link on the Web tab; the last lines say why.

**Update the site later:** upload the changed files to GitHub, then in the Bash console run
`cd ~/sadaqah && git pull && workon sadaqah-venv && pip install -r requirements.txt`, then press **Reload**.

**Start the demo again from fresh sample data:** run `rm -rf ~/sadaqah/data` and press **Reload**.

### Option B: Render (free, but asks for a card)
`render.yaml` is included. Choose *New → Blueprint* and enter a committee password when asked.
Render's free disk is wiped whenever the site sleeps, so the sample data is rebuilt each time.

## 4. Put it online for real use

For real data you need a host that keeps the database file between restarts. For about 200 users, the smallest server is plenty:

| Option | Rough cost | Notes |
|---|---|---|
| A small VPS (DigitalOcean, Hetzner, Vultr, AWS Lightsail…) | about US$4–6 / month | Recommended. Full control, and SQLite works perfectly |

Avoid free hosting that wipes its disk on restart: the database is a file and would be lost.

**On an Ubuntu VPS (short version):**
1. Copy the folder to the server, then run `python3 -m venv venv && . venv/bin/activate && pip install -r requirements.txt && python manage.py setup`.
2. In `.env`, set `HTTPS_ONLY=1`.
3. Run it as a service:
   `venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --workers 1`
   Use a `systemd` unit so it restarts automatically.
4. Put **Caddy** in front for free HTTPS, using a two-line Caddyfile:
   `sadaqah.yourmasjid.org { reverse_proxy 127.0.0.1:8000 }`
5. Back up every day: add `python manage.py backup` to cron and copy the `backups` folder off the server (for example to Google Drive).

Keep `--workers 1`. Sign-in throttling lives in memory, and one worker easily serves a few hundred users.

---

## 5. WhatsApp reminders

### Today (free, no setup)
On **Reminders** and **Collection**, each member who hasn't given yet has a green **WhatsApp** button.
Tapping it opens WhatsApp (phone or WhatsApp Web) with the gentle reminder already typed. The collector checks it and presses send.
Each tap is recorded in the log. It costs nothing because it is a normal chat from the collector's own WhatsApp.

### Later: automatic bulk sending (WhatsApp Business Cloud API)
1. Create a **Meta Business** account and verify the masjid or trust (business verification).
2. In Meta for Developers, create an app and add **WhatsApp**. Register a phone number that is **not** already used on the WhatsApp app.
3. Create a message template. Choose category **Utility**, language English, and 3 variables, for example:
   > Assalamu alaikum {{1}}. A gentle reminder from the Sadaqah Circle: your pledge of {{2}} for {{3}} has not been received yet. If you have already given, please ignore this. JazakAllahu khairan.
4. When it is approved, put these in `.env` and restart:
   ```
   WHATSAPP_MODE=cloud
   WA_PHONE_NUMBER_ID=...        (from the WhatsApp > API Setup page)
   WA_ACCESS_TOKEN=...           (create a permanent System User token)
   WA_TEMPLATE_NAME=sadaqah_reminder
   ```
5. The **"WhatsApp to N members"** button on Reminders becomes active and shows the estimated cost before sending.

Only message members who have agreed. Each member has a WhatsApp opt-in, and members can change it themselves under *Account*.

### WhatsApp pricing (Sri Lanka, Meta's rate card from 1 Oct 2026)
Meta charges per **delivered template message**:

| Message type | Price per message | Notes |
|---|---|---|
| **Utility** (payment reminders, receipts) | **about US$0.0020** (about Rs 0.60) | Use this for the Sadaqah reminders |
| Marketing (appeals, campaigns) | about US$0.0732 (about Rs 22) | About 37× dearer. Keep reminders factual so Meta classes them as Utility |
| Authentication (one-time codes) | about US$0.0020 | Not used by this app |
| Replies inside 24 h after a member messages you | free for the first 1,000 a month per number | |

**What it would cost you:** one reminder to 200 members comes to about US$0.40, or roughly **Rs 120 a month**.
Using Meta's Cloud API directly has no platform fee. Resellers (Twilio, Bird, etc.) add their own charge on top.
Prices change. Check <https://developers.facebook.com/docs/whatsapp/pricing> and update the cost in **Settings** so the estimate stays right.

---

## 6. Email reminders

Set these in `.env` and restart:
```
EMAIL_MODE=smtp
SMTP_HOST=smtp-relay.brevo.com     (or email-smtp.<region>.amazonaws.com, smtp.resend.com, smtp.gmail.com)
SMTP_PORT=587
SMTP_USER=...
SMTP_PASSWORD=...
EMAIL_FROM=Sadaqah Circle <no-reply@yourmasjid.org>
```

### Email pricing (transactional email)

| Provider | Price | Good for |
|---|---|---|
| **Brevo** | Free plan for small daily volumes, paid plans from about US$9 / month | Simple setup over SMTP |
| **Resend** | Free for 3,000 emails / month, then US$20 / month | Easiest developer setup |
| **Amazon SES** | About US$0.10–0.16 per 1,000 emails | Cheapest at scale, more setup |
| Gmail with an *app password* | Free | Fine for testing, with low daily limits |

At 200 members, monthly emails are **free** on any of these.
For good delivery (not spam), send from your own domain and add the SPF and DKIM records the provider gives you.

---

## 7. Safety and good practice

- Passwords are stored hashed (PBKDF2, 310,000 rounds). Temporary passwords must be changed at first sign-in.
- Every form is protected against cross-site requests (CSRF). Sign-in attempts are throttled.
- Security headers are set (CSP, no framing) and private pages are not cached.
- Disabling a team account or resetting a password signs that person out everywhere.
- There must always be at least one Owner, and there are never more than 9 active team accounts.
- Money is stored as whole cents, so totals never drift.
- Keep `.env` private. It holds the secret key and any API tokens.
- **Back up** the `data\sadaqah.db` file regularly (`python manage.py backup`).

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `python is not recognized` | Reinstall Python and tick **Add to PATH**, or run `py -3` instead of `python` |
| `run.bat` says it could not install packages | Check your internet connection, then run it again |
| Port 8000 is busy | Edit the last line of `run.bat` and use `--port 8080`, then open http://127.0.0.1:8080 |
| Forgot the owner password | `venv\Scripts\activate` then `python manage.py reset-owner` |
| Hijri date is a day off | Settings → *Hijri date adjustment* |
| Everyone is signed out after restarting | `SECRET_KEY` is missing from `.env`. Run `python manage.py setup` |

## 9. Project layout

```
app/
  main.py            public page, sign-in, member area, error pages
  admin.py           dashboard, collection, income & expense, reports, exports
  admin_people.py    members, profiles, import, password resets
  admin_messages.py  reminders (WhatsApp links, WhatsApp API, email)
  admin_settings.py  settings, team (max 9), activity log
  core.py            roles, sign-in, CSRF, templates
  db.py  queries.py  util.py  messaging.py  config.py
  templates/         HTML pages (Jinja2)
  static/            style.css, app.js, favicon
tests/test_app.py    end-to-end tests
manage.py            setup / demo / backup / reset-owner
run.bat  run.sh      one-click start
```

**Ideas for the next phase:** Tamil and Sinhala translations, online card payments (PayHere), a monthly automatic statement emailed to trustees, and SMS reminders for members without WhatsApp.
