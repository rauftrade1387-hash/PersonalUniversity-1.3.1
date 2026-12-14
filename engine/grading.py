import sqlite3, json, datetime, hashlib
from engine.db import connect, audit


def gpa(points, credits):
    tp = sum(p * c for p, c in zip(points, credits)); tc = sum(credits)
    return round(tp / tc, 2) if tc else 0.0


def course_total(con, uid, course):
    """Weighted score of a course, 0..100, using its assessment weights."""
    w = json.loads(course["assessment"])
    comp = {"quiz": "exam", "midterm": "exam-middle", "final": "exam-final", "project": "assignment"}
    got = 0.0; used = 0.0
    for key, weight in w.items():
        if key == "oral": kind = "oral"
        else: kind = comp.get(key, key)
        rows = []
        if kind == "exam":
            rows = con.execute("SELECT score,max_score FROM exams WHERE user_id=? AND course_id=? AND kind IN ('quiz','stage')", (uid, course["id"])).fetchall()
        elif kind == "exam-middle":
            rows = con.execute("SELECT score,max_score FROM exams WHERE user_id=? AND course_id=? AND kind='midterm'", (uid, course["id"])).fetchall()
        elif kind == "exam-final":
            rows = con.execute("SELECT score,max_score FROM exams WHERE user_id=? AND course_id=? AND kind='final'", (uid, course["id"])).fetchall()
        elif kind == "assignment":
            rows = con.execute("SELECT score,max_score FROM assignments WHERE user_id=? AND course_id=? AND score IS NOT NULL", (uid, course["id"])).fetchall()
        elif kind == "oral":
            rows = con.execute("SELECT score,max_score FROM oral_sessions WHERE user_id=? AND course_id=?", (uid, course["id"])).fetchall()
        if not rows:
            continue
        pct = sum(r[0] for r in rows) / max(1e-9, sum(r[1] for r in rows)) * 100
        got += min(100, pct) * weight; used += weight
    if used == 0:
        return None
    return round(got / used, 2)


def transcript(uid, pid):
    con = connect()
    courses = [dict(r) for r in con.execute("SELECT * FROM courses WHERE program_id=? ORDER BY semester_no,code", (pid,))]
    rows = []; pts = []; crs = []
    for c in courses:
        t = course_total(con, uid, c)
        if t is None:
            continue
        letter = "A" if t >= 90 else "B" if t >= 80 else "C" if t >= 70 else "D" if t >= 60 else "F"
        gp = {"A": 4.0, "B": 3.0, "C": 2.0, "D": 1.0, "F": 0.0}[letter]
        rows.append({"course_id": c["id"], "code": c["code"], "title": c["title_fa"],
                     "semester": c["semester_no"], "credits": c["credits"], "score": t,
                     "letter": letter, "points": gp})
        pts.append(gp); crs.append(c["credits"])
    total_credits = con.execute("SELECT total_credits FROM programs WHERE id=?", (pid,)).fetchone()[0]
    # credits shown as "earned" only when passed (points>0); but study progress must
    # also reflect topics completed without a grade yet, so use two separate numbers.
    earned = sum(c["credits"] for c in rows if c["points"] > 0)
    graded_credits = sum(c["credits"] for c in rows if c["score"] is not None and c["score"] > 0)
    # topic-level coverage over every course in the programme
    cov_num = 0.0; cov_den = 0
    for c in courses:
        topics = json.loads(c["syllabus"])
        if not topics: continue
        done = con.execute("SELECT COUNT(*) FROM study_days WHERE user_id=? AND course_id=? AND status='done'",
                           (uid, c["id"])).fetchone()[0]
        cov_num += min(done, len(topics)) * c["credits"] / len(topics)
        cov_den += c["credits"]
    coverage = round(cov_num / cov_den * 100, 1) if cov_den else 0.0
    overall = gpa(pts, crs)
    skills = [dict(r) for r in con.execute("SELECT name,level FROM skills WHERE user_id=? AND program_id=?", (uid, pid))]
    points = con.execute("SELECT COALESCE(SUM(points),0) FROM rewards WHERE user_id=?", (uid,)).fetchone()[0]
    con.close()
    return {"program_id": pid, "courses": rows, "gpa": overall,
            "progress_pct": coverage,
            "credits_progress_pct": round(earned / total_credits * 100, 1) if total_credits else 0,
            "credits_earned": earned, "credits_started": round(graded_credits, 1),
            "credits_total": total_credits,
            "skills": skills, "points": points}


def add_grade(uid, pid, course_id, component, score, max_score, term=1):
    if not course_id:
        raise ValueError("course_id required")
    if not (0 <= score <= max_score):
        raise ValueError("score outside 0..max")
    con = connect()
    with con:
        con.execute("INSERT INTO grades(user_id,program_id,course_id,term,component,score,max_score,at) VALUES(?,?,?,?,?,?,?,?)",
                    (uid, pid, course_id, term, component, score, max_score, datetime.datetime.now().isoformat()))
    con.close()
    audit("grade.add", uid=uid, course=course_id, component=component, score=score, max=max_score)
