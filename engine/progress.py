"""Study-time tracking and skill accumulation.

Two things the app promised but never recorded:
  * how long the student actually studied (the planner only had a *budget*);
  * the skills each finished course builds.

Both are derived from real activity, never fabricated: time comes from explicit
timer sessions, skills from completed syllabi.
"""
import json, datetime
from engine.db import connect, audit


def start_session(uid, program_id, course_id, topic_index=None, day=None):
    """Begin a timed study session. Returns its id."""
    day = day or datetime.date.today().isoformat()
    con = connect()
    try:
        c = con.execute("SELECT program_id, syllabus FROM courses WHERE id=?", (course_id,)).fetchone()
        if not c:
            raise ValueError("unknown course")
        if c["program_id"] != program_id:
            raise ValueError("course does not belong to this programme")
        n = len(json.loads(c["syllabus"]))
        ti = 0 if topic_index is None else int(topic_index)
        if not (0 <= ti < n):
            raise ValueError("topic_index out of range")
        with con:
            cur = con.execute(
                "INSERT INTO study_sessions(user_id, program_id, course_id, topic_index, started_at, day)"
                " VALUES(?,?,?,?,?,?)",
                (uid, program_id, course_id, ti, datetime.datetime.now().isoformat(), day))
            sid = cur.lastrowid
    finally:
        con.close()
    audit("study.session.start", uid=uid, course=course_id, session=sid)
    return {"id": sid, "started_at": datetime.datetime.now().isoformat()}


def stop_session(uid, session_id, note=""):
    """Close a session and record its real duration in whole minutes."""
    con = connect()
    try:
        row = con.execute("SELECT * FROM study_sessions WHERE id=? AND user_id=?",
                          (session_id, uid)).fetchone()
        if not row:
            raise ValueError("unknown session")
        if row["ended_at"]:
            raise ValueError("session already closed")
        now = datetime.datetime.now()
        started = datetime.datetime.fromisoformat(row["started_at"])
        minutes = max(1, int(round((now - started).total_seconds() / 60)))
        with con:
            con.execute("UPDATE study_sessions SET ended_at=?, minutes=?, note=? WHERE id=?",
                        (now.isoformat(), minutes, note, session_id))
    finally:
        con.close()
    audit("study.session.stop", uid=uid, session=session_id, minutes=minutes)
    return {"minutes": minutes}


def time_stats(uid, days=14, day=None):
    """Real study minutes per day, and totals per programme."""
    con = connect()
    try:
        rows = con.execute(
            "SELECT day, program_id, COALESCE(SUM(minutes),0) AS mins FROM study_sessions"
            " WHERE user_id=? AND minutes IS NOT NULL GROUP BY day, program_id", (uid,)).fetchall()
    finally:
        con.close()
    per_day = {}
    per_prog = {}
    total = 0
    for r in rows:
        per_day[r["day"]] = per_day.get(r["day"], 0) + r["mins"]
        per_prog[r["program_id"]] = per_prog.get(r["program_id"], 0) + r["mins"]
        total += r["mins"]
    today = day or datetime.date.today().isoformat()
    # last N days, zero-filled so the chart has no gaps
    base = datetime.date.fromisoformat(today)
    series = []
    for i in range(days - 1, -1, -1):
        d = (base - datetime.timedelta(days=i)).isoformat()
        series.append({"day": d, "minutes": per_day.get(d, 0)})
    active = [s for s in series if s["minutes"]]
    return {"today_minutes": per_day.get(today, 0), "total_minutes": total,
            "avg_active_minutes": round(sum(s["minutes"] for s in active) / len(active), 1) if active else 0,
            "series": series, "by_program": per_prog,
            "sessions": len(rows)}


def sync_skills(uid, program_id=None):
    """A skill appears when every topic of its course is completed."""
    con = connect()
    added = []
    try:
        q = "SELECT * FROM courses" + (" WHERE program_id=?" if program_id else "")
        courses = con.execute(q, ((program_id,) if program_id else ())).fetchall()
        for c in courses:
            topics = json.loads(c["syllabus"])
            if not topics:
                continue
            done = con.execute(
                "SELECT COUNT(*) FROM study_days WHERE user_id=? AND course_id=? AND status='done'",
                (uid, c["id"])).fetchone()[0]
            if done < len(topics):
                continue
            exists = con.execute("SELECT 1 FROM skills WHERE user_id=? AND name=?",
                                 (uid, c["title_fa"])).fetchone()
            if exists:
                continue
            with con:
                con.execute("INSERT INTO skills(user_id,program_id,name,level,at) VALUES(?,?,?,?,?)",
                            (uid, c["program_id"], c["title_fa"], c["credits"],
                             datetime.datetime.now().isoformat()))
            added.append(c["title_fa"])
    finally:
        con.close()
    if added:
        audit("skills.sync", uid=uid, added=len(added))
    return {"added": added}
