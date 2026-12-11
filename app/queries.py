"""Read-side calculations shared by several pages."""
from . import util as U


def totals(c, s) -> dict:
    """Fundraising progress for the public page and dashboard."""
    raised = c.execute("SELECT COALESCE(SUM(amount),0) FROM donations WHERE voided=0").fetchone()[0]
    spent = c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE voided=0").fetchone()[0]
    opening = int(s.get("opening_raised") or 0)
    target = int(s.get("target_amount") or 0)
    total = raised + opening
    pct = min(100.0, total * 100 / target) if target else 0.0
    givers = c.execute("SELECT COUNT(DISTINCT COALESCE(user_id, -id)) FROM donations WHERE voided=0").fetchone()[0]
    return dict(raised=raised, opening=opening, total=total, target=target, spent=spent,
                cash=raised + opening - spent, pct=round(pct, 1), pct_floor=int(pct),
                remaining=max(0, target - total), givers=givers)


def month_rows(c, m: str):
    """Every active pledging member with what has been received for month m."""
    rows = c.execute(
        """SELECT u.*, COALESCE(SUM(d.amount),0) AS received, MAX(d.id) AS last_donation
           FROM users u
           LEFT JOIN donations d ON d.user_id=u.id AND d.for_month=? AND d.kind='monthly' AND d.voided=0
           WHERE u.role='member' AND u.active=1 AND u.pledge>0 AND substr(COALESCE(u.joined_on,'2000'),1,7)<=?
           GROUP BY u.id ORDER BY u.name COLLATE NOCASE""", (m, m)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["left"] = max(0, r["pledge"] - r["received"])
        d["status"] = "received" if d["left"] == 0 else ("partial" if r["received"] else "pending")
        out.append(d)
    return out


def month_summary(rows) -> dict:
    expected = sum(r["pledge"] for r in rows)
    received = sum(min(r["received"], r["pledge"]) for r in rows)
    done = sum(1 for r in rows if r["status"] == "received")
    return dict(expected=expected, received=received, members=len(rows), done=done,
                waiting=len(rows) - done, outstanding=expected - received,
                pct=round(received * 100 / expected) if expected else 0)


def month_flow(c, m: str) -> tuple[int, int]:
    inc = c.execute("SELECT COALESCE(SUM(amount),0) FROM donations WHERE voided=0 AND substr(paid_on,1,7)=?",
                    (m,)).fetchone()[0]
    exp = c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE voided=0 AND substr(spent_on,1,7)=?",
                    (m,)).fetchone()[0]
    return inc, exp


def year_bars(c, m: str):
    """Last 12 months of income ending with month m."""
    months = [U.month_add(m, -i) for i in range(11, -1, -1)]
    got = {r[0]: r[1] for r in c.execute(
        "SELECT substr(paid_on,1,7), SUM(amount) FROM donations WHERE voided=0 AND substr(paid_on,1,7) BETWEEN ? AND ? "
        "GROUP BY 1", (months[0], months[-1]))}
    bars = [(k, got.get(k, 0)) for k in months]
    top = max([v for _, v in bars] + [1])
    return bars, top


def add_donation(c, *, user_id, donor_name, amount, paid_on, for_month, kind, method, reference, note, actor_id):
    cur = c.execute(
        "INSERT INTO donations(user_id,donor_name,amount,paid_on,for_month,kind,method,reference,note,created_by) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (user_id, donor_name, amount, paid_on, for_month, kind, method, reference, note, actor_id))
    did = cur.lastrowid
    receipt = f"SC-{paid_on[:4]}-{did:05d}"
    c.execute("UPDATE donations SET receipt_no=? WHERE id=?", (receipt, did))
    return did, receipt


def recent_duplicate(c, user_id, for_month, amount) -> bool:
    """Guards against a double tap on 'Record' saving the same payment twice."""
    return c.execute(
        "SELECT 1 FROM donations WHERE user_id=? AND for_month IS ? AND amount=? AND voided=0 "
        "AND created_at >= datetime('now','-20 seconds')", (user_id, for_month, amount)).fetchone() is not None


def next_member_code(c) -> str:
    n = c.execute("SELECT COALESCE(MAX(CAST(substr(code,3) AS INTEGER)),0) FROM users WHERE code LIKE 'M-%'").fetchone()[0]
    return f"M-{n + 1:03d}"


def areas(c) -> list[str]:
    return [r[0] for r in c.execute(
        "SELECT DISTINCT area FROM users WHERE role='member' AND area IS NOT NULL AND area!='' ORDER BY area")]
