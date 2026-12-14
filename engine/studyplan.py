"""Study-planning preferences: daily time budget, per-programme priority, and
reminders. Kept separate from the prereq logic so nothing can break the
curriculum structure the planner depends on.
"""
import json, datetime
from engine.db import connect, audit

DEFAULTS = {
    "daily_minutes": 90,          # total study time per day across all programmes
    "session_minutes": 30,        # length of one study block
    "program_order": ["syrian-law", "british-politics", "us-cyber", "us-intel"],
    "reminder_time": "19:00",     # local HH:MM
    "reminders_enabled": True,
    "rest_day": 5,                # Friday (0=Monday ... 6=Sunday per Python)
    "review_ratio": 0.2,          # share of the budget reserved for review
}


def get_settings(uid):
    con = connect()
    row = con.execute("SELECT settings FROM users WHERE id=?", (uid,)).fetchone()
    con.close()
    if not row:
        raise ValueError("unknown user")
    try:
        stored = json.loads(row[0] or "{}")
    except json.JSONDecodeError:
        stored = {}
    out = dict(DEFAULTS)
    out.update({k: v for k, v in stored.items() if k in DEFAULTS})
    # keep only real programmes in the order list
    con = connect()
    valid = {r[0] for r in con.execute("SELECT id FROM programs")}
    con.close()
    order = [p for p in out["program_order"] if p in valid]
    for p in valid:
        if p not in order:
            order.append(p)
    out["program_order"] = order
    return out


def save_settings(uid, patch):
    """Validate then persist. Unknown keys are ignored, bad values rejected."""
    cur = get_settings(uid)
    new = dict(cur)
    for k, v in (patch or {}).items():
        if k not in DEFAULTS:
            continue
        if k in ("daily_minutes",):
            v = int(v)
            if not (5 <= v <= 720):
                raise ValueError("daily_minutes must be 5..720")
        elif k == "session_minutes":
            v = int(v)
            if not (5 <= v <= 180):
                raise ValueError("session_minutes must be 5..180")
        elif k == "rest_day":
            v = int(v)
            if not (0 <= v <= 6):
                raise ValueError("rest_day must be 0..6")
        elif k == "review_ratio":
            v = float(v)
            if not (0.0 <= v <= 0.6):
                raise ValueError("review_ratio must be 0..0.6")
        elif k == "reminder_time":
            try:
                h, m = str(v).split(":")
                if not (0 <= int(h) <= 23 and 0 <= int(m) <= 59):
                    raise ValueError
            except ValueError:
                raise ValueError("reminder_time must be HH:MM")
        elif k == "program_order":
            if not isinstance(v, list):
                raise ValueError("program_order must be a list")
        new[k] = v
    con = connect()
    with con:
        con.execute("UPDATE users SET settings=? WHERE id=?", (json.dumps(new, ensure_ascii=False), uid))
    con.close()
    audit("settings.save", uid=uid, keys=list(patch or {}))
    return new


def daily_budget(uid, day=None):
    """Split the daily budget into study blocks, respecting programme priority.

    The planner's prereq rules are untouched: this only decides how many minutes
    each programme gets today and how much of that is reserved for review.
    """
    s = get_settings(uid)
    day = day or datetime.date.today().isoformat()
    is_rest = datetime.date.fromisoformat(day).weekday() == s["rest_day"]
    total = 0 if is_rest else s["daily_minutes"]
    order = s["program_order"]
    per = total // max(1, len(order))
    blocks = []
    remaining = total
    for i, pid in enumerate(order):
        # give the last programme whatever is left so the budget always adds up
        mins = per if i < len(order) - 1 else remaining
        mins = max(0, min(mins, remaining))
        remaining -= mins
        if mins <= 0:
            blocks.append({"program_id": pid, "minutes": 0, "review_minutes": 0,
                           "sessions": 0, "skipped_reason": "بودجه روز تمام شد"})
            continue
        review = int(round(mins * s["review_ratio"]))
        blocks.append({
            "program_id": pid, "minutes": mins, "review_minutes": review,
            "sessions": max(1, mins // max(5, s["session_minutes"])),
            "skipped_reason": None,
        })
    return {"day": day, "rest_day": is_rest, "total_minutes": total,
            "session_minutes": s["session_minutes"], "blocks": blocks,
            "reminder_time": s["reminder_time"], "reminders_enabled": s["reminders_enabled"]}


def reminders(uid, day=None):
    """Concrete reminders for a day: what to study, when, and what is overdue."""
    day = day or datetime.date.today().isoformat()
    budget = daily_budget(uid, day)
    con = connect()
    items = []
    for b in budget["blocks"]:
        pid = b["program_id"]
        carried = con.execute(
            "SELECT COUNT(*) FROM study_days WHERE user_id=? AND program_id=? AND day<? "
            "AND (status='carried' OR source_day IS NOT NULL)", (uid, pid, day)).fetchone()[0]
        probe = con.execute(
            "SELECT COUNT(*) FROM study_days WHERE user_id=? AND program_id=? AND status='done' AND day=?",
            (uid, pid, day)).fetchone()[0]
        if b["minutes"] == 0:
            continue
        items.append({
            "program_id": pid,
            "time": budget["reminder_time"],
            "minutes": b["minutes"],
            "message": ("درس ناتمام از روز قبل — اول همان را تکمیل کن"
                        if carried else
                        ("امروز جلسه‌ای ثبت شده است" if probe else "جلسه امروز هنوز شروع نشده")),
            "overdue_count": carried,
        })
    exams = con.execute(
        "SELECT COUNT(*) FROM exams WHERE user_id=? AND taken_at LIKE ?", (uid, day + "%")).fetchone()[0]
    con.close()
    return {"day": day, "enabled": budget["reminders_enabled"], "at": budget["reminder_time"],
            "items": items, "exams_today": exams}
