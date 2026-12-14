"""Prerequisite-aware daily planner enforcing the carry-over rule."""
import json, datetime
from engine.db import connect, audit


def _courses(con, pid):
    return [dict(r) for r in con.execute("SELECT * FROM courses WHERE program_id=?", (pid,))]


def course_progress(con, uid, course):
    """A topic is complete only if explicitly marked done on a real day row."""
    done = {r[0] for r in con.execute(
        "SELECT topic_index FROM study_days WHERE user_id=? AND course_id=? AND status='done'", (uid, course["id"]))}
    return done


def prereqs_met(con, uid, course):
    pre = json.loads(course["prereqs"])
    if not pre:
        return True, []
    missing = []
    for pid in pre:
        row = con.execute("SELECT syllabus FROM courses WHERE id=?", (pid,)).fetchone()
        if not row:
            continue
        n = len(json.loads(row[0]))
        done = con.execute("SELECT COUNT(*) FROM study_days WHERE user_id=? AND course_id=? AND status='done'",
                           (uid, pid)).fetchone()[0]
        if done < n:
            missing.append(pid)
    return (len(missing) == 0), missing


def next_topic(con, uid, course):
    done = course_progress(con, uid, course)
    topics = json.loads(course["syllabus"])
    for i in range(len(topics)):
        if i not in done:
            return i
    return None


def active_course(con, uid, pid):
    """Semester-by-semester progression.

    A student finishes the current semester before the next one opens (this is
    how a real undergraduate plan works and it also fixes the audit finding that
    same-semester prerequisites were ignored). Within the semester, prerequisite
    order still applies via the explicit prereq list.
    """
    courses = sorted(_courses(con, pid), key=lambda c: (c["semester_no"], c["code"]))
    for sem in sorted({c["semester_no"] for c in courses}):
        block = [c for c in courses if c["semester_no"] == sem]
        # prerequisite chain inside the semester: attempt courses whose prereqs
        # are met and that still have topics left, lowest code first
        progress = True
        while progress:
            progress = False
            for c in block:
                ok, _ = prereqs_met(con, uid, c)
                if ok and next_topic(con, uid, c) is not None:
                    return c
        # semester not finished: if nothing is actionable, stop here (do not skip)
        if any(next_topic(con, uid, c) is not None for c in block):
            return None
    return None


def build_day(uid, pid, day):
    con = connect()
    day = day or datetime.date.today().isoformat()
    try:
        plan = {"program_id": pid, "day": day, "carried": [], "today": None}

        # 1) anything submitted as unfinished on an earlier day (source_day set is
        #    needed because later days may already have a 'pending' placeholder row)
        rows = con.execute(
            "SELECT * FROM study_days WHERE user_id=? AND program_id=? AND day<? "
            "AND (status='carried' OR source_day IS NOT NULL) ORDER BY day", (uid, pid, day)).fetchall()
        for row in rows:
            if mark_done(con, uid, row["course_id"], row["topic_index"]):
                continue
            c = con.execute("SELECT * FROM courses WHERE id=?", (row["course_id"],)).fetchone()
            if not c:
                continue
            topics = json.loads(c["syllabus"])
            item = {"course_id": row["course_id"], "title": c["title_fa"], "code": c["code"],
                    "topic_index": row["topic_index"],
                    "topic": topics[row["topic_index"]] if row["topic_index"] < len(topics) else None,
                    "origin_day": row["source_day"] or row["day"],
                    "resources": json.loads(c["resources"])}
            if item not in plan["carried"]:
                plan["carried"].append(item)

        # 2) an unfinished item belonging to *this* day (started today, not done)
        today_carried = con.execute(
            "SELECT * FROM study_days WHERE user_id=? AND program_id=? AND day=? AND status='carried' "
            "ORDER BY course_id, topic_index LIMIT 1", (uid, pid, day)).fetchone()
        if today_carried and not plan["carried"]:
            c = con.execute("SELECT * FROM courses WHERE id=?", (today_carried["course_id"],)).fetchone()
            if c:
                topics = json.loads(c["syllabus"])
                plan["carried"].append({
                    "course_id": c["id"], "title": c["title_fa"], "code": c["code"],
                    "topic_index": today_carried["topic_index"],
                    "topic": topics[today_carried["topic_index"]],
                    "origin_day": day, "resources": json.loads(c["resources"]),
                    "same_day": True})

        if plan["carried"]:
            base = plan["carried"][0]
            plan["today"] = {"course_id": base["course_id"], "code": base["code"], "title": base["title"],
                             "topic_index": base["topic_index"], "topic": base["topic"],
                             "resources": base["resources"],
                             "blocked_by_carryover": not base.get("same_day"),
                             "resumed_same_day": bool(base.get("same_day"))}
            plan["note"] = ("این سرفصل را ناتمام گذاشتید؛ تا تکمیل نکنید درس بعدی این مسیر فعال نمی‌شود."
                            if base.get("same_day") else
                            "درس ناتمام روز قبل — تا تکمیل آن، درس بعدی این رشته فعال نمی‌شود.")
            return plan

        c = active_course(con, uid, pid)
        if not c:
            plan["note"] = "همه دروس در دسترس این رشته تکمیل شده‌اند."
            return plan
        ti = next_topic(con, uid, c)
        if ti is None:
            return plan
        topics = json.loads(c["syllabus"])
        plan["today"] = {"course_id": c["id"], "code": c["code"], "title": c["title_fa"],
                         "topic_index": ti, "topic": topics[ti],
                         "resources": json.loads(c["resources"]),
                         "review": topics[max(0, ti - 1)] if ti > 0 else None}
        return plan
    finally:
        con.close()


def mark_done(con, uid, course_id, topic_index):
    return con.execute("SELECT 1 FROM study_days WHERE user_id=? AND course_id=? AND topic_index=? "
                       "AND status='done' LIMIT 1", (uid, course_id, topic_index)).fetchone() is not None


def mark(uid, pid, course_id, topic_index, status, day=None, note=""):
    """Record real study progress. Everything is validated against the curriculum:
    a fabricated course/topic can no longer inflate progress or GPA."""
    assert status in ("done", "carried", "skipped")
    day = day or datetime.date.today().isoformat()
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        raise ValueError("invalid day (expected YYYY-MM-DD)")
    con = connect()
    try:
        c = con.execute("SELECT * FROM courses WHERE id=?", (course_id,)).fetchone()
        if not c:
            raise ValueError("unknown course")
        if c["program_id"] != pid:
            raise ValueError("course does not belong to this programme")
        if not (0 <= int(topic_index) < len(json.loads(c["syllabus"]))):
            raise ValueError("topic_index out of range")
        if not con.execute("SELECT 1 FROM enrollments WHERE user_id=? AND program_id=?", (uid, pid)).fetchone():
            raise ValueError("not enrolled in this programme")
        with con:
            con.execute("""INSERT INTO study_days(user_id,program_id,day,course_id,topic_index,status,note,completed_at)
                           VALUES(?,?,?,?,?,?,?,?)
                           ON CONFLICT(user_id,program_id,day,course_id,topic_index)
                           DO UPDATE SET status=excluded.status, note=excluded.note, completed_at=excluded.completed_at""",
                        (uid, pid, day, course_id, topic_index, status, note,
                         datetime.datetime.now().isoformat() if status == "done" else None))
            if status == "carried":
                tomorrow = (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()
                con.execute("""INSERT OR IGNORE INTO study_days(user_id,program_id,day,course_id,topic_index,status,source_day)
                               VALUES(?,?,?,?,?,'pending',?)""",
                            (uid, pid, tomorrow, course_id, topic_index, day))
            if status == "done":
                con.execute("DELETE FROM study_days WHERE user_id=? AND program_id=? AND status='pending' AND day>? AND course_id=? AND topic_index=?",
                            (uid, pid, day, course_id, topic_index))
                con.execute("INSERT INTO rewards(user_id,points,reason,at) VALUES(?,?,?,?)",
                            (uid, 10, f"topic done {course_id}#{topic_index}", datetime.datetime.now().isoformat()))
    finally:
        con.close()
    audit("study.mark", uid=uid, course=course_id, topic=topic_index, status=status, day=day)
    return {"ok": True}


def active_after(uid, pid):
    """Expose the planner's next topic for tests / UI."""
    con = connect()
    try:
        c = active_course(con, uid, pid)
        if not c:
            return None
        ti = next_topic(con, uid, c)
        return {"course_id": c["id"], "topic_index": ti}
    finally:
        con.close()
