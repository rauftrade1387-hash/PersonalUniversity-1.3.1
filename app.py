import json, datetime, os, sqlite3
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from engine import db, planner, grading, ai, labs, translate, studyplan, llm, progress
from engine.db import connect

APP_DIR = Path(__file__).resolve().parent
WEB = APP_DIR / "web"
app = FastAPI(title="Personal University", version="1.0")

def guard(uid) -> int:
    """Validate and NORMALISE the user id. Returns the int id.

    Returning the original argument was a real bug: callers passed the raw
    request value, so a valid-but-stringly-typed id could write rows under a
    different key. Always use the return value.
    """
    try:
        uid = int(uid)
    except (TypeError, ValueError):
        raise HTTPException(400, "uid required")
    con = connect()
    r = con.execute("SELECT id FROM users WHERE id=?", (uid,)).fetchone()
    con.close()
    if not r:
        raise HTTPException(401, "unknown user")
    return uid

# ---------- models ----------
class UserIn(BaseModel): name: str
class MarkIn(BaseModel): uid:int; program_id:str; course_id:str; topic_index:int; status:str; day:str|None=None; note:str=""
class ExamIn(BaseModel): uid:int; course_id:str; kind:str; title:str; answers:list; items:list
class GradeIn(BaseModel): uid:int; program_id:str; course_id:str; component:str; score:float; max_score:float; term:int=1
class SimIn(BaseModel): uid:int; program_id:str; scenario_id:str; answers:list
class OralFinish(BaseModel): uid:int; course_id:str; kind:str; transcript:str; questions:list; answers:list|None=None
class AsgIn(BaseModel): uid:int; course_id:str; title:str; kind:str="homework"; due:str|None=None
class AsgScore(BaseModel): score:float; max_score:float=100
class RestoreIn(BaseModel): path:str
class TranslateLessonIn(BaseModel): course_id:str; topic_index:int; target:str="fa"
class TranslateDocIn(BaseModel): text:str; target:str="fa"; title:str=""
class LexiconIn(BaseModel): term:str; lang:str; translation:str; notes:str=""

# ---------- bootstrap ----------
@app.get("/api/health")
def health():
    return {"ok": True, "integrity": db.integrity(), "version": "1.0"}

@app.get("/api/bootstrap")
def bootstrap():
    con = connect()
    u = con.execute("SELECT * FROM users ORDER BY id LIMIT 1").fetchone()
    if not u:
        with con:
            con.execute("INSERT INTO users(name,created_at) VALUES(?,?)", ("دانشجو", datetime.datetime.now().isoformat()))
            uid = con.execute("SELECT id FROM users ORDER BY id DESC LIMIT 1").fetchone()[0]
            for p in ["syrian-law", "british-politics", "us-cyber", "us-intel"]:
                con.execute("INSERT INTO enrollments(user_id,program_id,current_term,started_at) VALUES(?,?,1,?)",
                            (uid, p, datetime.datetime.now().isoformat()))
        u = con.execute("SELECT * FROM users ORDER BY id LIMIT 1").fetchone()
    programs = [dict(r) for r in con.execute("SELECT * FROM programs")]
    con.close()
    return {"user": dict(u), "programs": programs, "disclaimer":
            "این برنامه یک ابزار آموزشی شخصی است و هیچ مدرک دانشگاهی رسمی یا تأییدشده اعطا نمی‌کند."}

@app.post("/api/user")
def set_user(body: UserIn):
    con = connect()
    with con:
        con.execute("INSERT INTO users(name,created_at) VALUES(?,?)", (body.name, datetime.datetime.now().isoformat()))
        uid = con.execute("SELECT id FROM users ORDER BY id DESC LIMIT 1").fetchone()[0]
        # a new student starts enrolled in all four programmes
        for pid in ("syrian-law", "british-politics", "us-cyber", "us-intel"):
            con.execute("INSERT INTO enrollments(user_id,program_id,current_term,started_at) VALUES(?,?,1,?)",
                        (uid, pid, datetime.datetime.now().isoformat()))
    con.close(); return {"id": uid}


@app.post("/api/enroll")
def enroll(body: dict):
    uid = guard(body.get("uid"))
    pid = body.get("program_id")
    con = connect()
    ok = con.execute("SELECT 1 FROM programs WHERE id=?", (pid,)).fetchone()
    if not ok:
        con.close(); raise HTTPException(404, "unknown programme")
    with con:
        con.execute("INSERT OR IGNORE INTO enrollments(user_id,program_id,current_term,started_at) VALUES(?,?,1,?)",
                    (uid, pid, datetime.datetime.now().isoformat()))
    con.close(); return {"ok": True}

@app.get("/api/programs/{pid}/courses")
def courses(pid: str):
    con = connect()
    rows = [dict(r) for r in con.execute("SELECT * FROM courses WHERE program_id=? ORDER BY semester_no,code", (pid,))]
    con.close()
    for r in rows:
        for k in ("prereqs","objectives","syllabus","resources","activities","assessment"):
            r[k] = json.loads(r[k])
    return rows

@app.get("/api/curriculum")
def curriculum_overview():
    """Full degree plan per programme, grouped by semester with credits and prereqs."""
    con = connect()
    out = []
    for p in con.execute("SELECT * FROM programs").fetchall():
        courses = [dict(r) for r in con.execute(
            "SELECT * FROM courses WHERE program_id=? ORDER BY semester_no,code", (p["id"],))]
        sems = {}
        for c in courses:
            sem = c["semester_no"]
            sems.setdefault(sem, {"semester": sem, "credits": 0, "courses": []})
            sems[sem]["credits"] += c["credits"]
            sems[sem]["courses"].append({
                "code": c["code"], "title_fa": c["title_fa"], "title_en": c["title_en"],
                "credits": c["credits"], "prereqs": json.loads(c["prereqs"]),
                "topics": json.loads(c["syllabus"])})
        out.append({"id": p["id"], "title_fa": p["title_fa"], "title_en": p["title_en"],
                    "country": p["country"], "total_credits": p["total_credits"],
                    "semester_count": len(sems), "course_count": len(courses),
                    "topic_count": sum(len(json.loads(c["syllabus"])) for c in courses),
                    "semesters": [sems[k] for k in sorted(sems)]})
    con.close()
    return out


@app.get("/api/dashboard")
def dashboard(uid: int, day: str|None = None):
    guard(uid)
    out = []
    con = connect()
    for p in con.execute("SELECT * FROM programs").fetchall():
        plan = planner.build_day(uid, p["id"], day)
        all_c = con.execute("SELECT COUNT(*) FROM courses WHERE program_id=?", (p["id"],)).fetchone()[0]
        done_courses = 0
        for c in con.execute("SELECT id,syllabus FROM courses WHERE program_id=?", (p["id"],)).fetchall():
            n = len(json.loads(c["syllabus"]))
            d = con.execute("SELECT COUNT(*) FROM study_days WHERE user_id=? AND course_id=? AND status='done'", (uid, c["id"])).fetchone()[0]
            if d >= n: done_courses += 1
        tr = grading.transcript(uid, p["id"])
        upcoming = [dict(r) for r in con.execute(
            "SELECT id,title,score,max_score,taken_at FROM exams WHERE user_id=? AND course_id LIKE ? ORDER BY id DESC LIMIT 3",
            (uid, p["id"] + ":%"))]
        out.append({"program": dict(p), "plan": plan, "courses": all_c, "courses_done": done_courses,
                    "gpa": tr["gpa"], "progress_pct": tr["progress_pct"], "points": tr["points"],
                    "recent_exams": upcoming})
    con.close()
    return {"uid": uid, "day": day or datetime.date.today().isoformat(), "programs": out}

# ---------------- study plan settings & reminders (FR-03/FR-10) ----------------
@app.get("/api/settings")
def get_settings(uid: int):
    guard(uid)
    return {"settings": studyplan.get_settings(uid), "budget": studyplan.daily_budget(uid)}


@app.post("/api/settings")
def set_settings(body: dict):
    uid = guard(body.get("uid"))
    patch = body.get("settings") or {k: v for k, v in body.items() if k != "uid"}
    try:
        new = studyplan.save_settings(uid, patch)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"settings": new, "budget": studyplan.daily_budget(uid)}


@app.get("/api/reminders")
def get_reminders(uid: int, day: str|None = None):
    guard(uid)
    return studyplan.reminders(uid, day)


# ---------------- study time & skills ----------------
@app.post("/api/study/start")
def study_start(body: dict):
    uid = guard(body.get("uid"))
    try:
        return progress.start_session(uid, body.get("program_id"), body.get("course_id"),
                                      body.get("topic_index"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/study/stop")
def study_stop(body: dict):
    uid = guard(body.get("uid"))
    try:
        return progress.stop_session(uid, int(body.get("id") or 0), str(body.get("note") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/study/time")
def study_time(uid: int, days: int = 14):
    guard(uid)
    return progress.time_stats(uid, max(1, min(days, 365)))


@app.get("/api/skills")
def skills(uid: int, program_id: str|None = None):
    guard(uid)
    progress.sync_skills(uid, program_id)
    con = connect()
    rows = [dict(r) for r in con.execute(
        "SELECT name, program_id, level, at FROM skills WHERE user_id=? ORDER BY id DESC", (uid,))]
    con.close()
    return rows


@app.get("/api/plan")
def plan(uid:int, program_id:str, day:str|None=None):
    guard(uid); return planner.build_day(uid, program_id, day)

@app.post("/api/plan/mark")
def mark(body: MarkIn):
    guard(body.uid)
    if body.status not in ("done", "carried", "skipped"):
        raise HTTPException(400, "bad status")
    try:
        return planner.mark(body.uid, body.program_id, body.course_id, body.topic_index, body.status, body.day, body.note)
    except AssertionError:
        raise HTTPException(400, "bad status")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except sqlite3.IntegrityError as e:
        raise HTTPException(400, str(e))
    finally:
        if body.status == "done":
            try:
                progress.sync_skills(body.uid, body.program_id)
            except Exception:
                pass

@app.get("/api/course/{cid:path}")
def course(cid: str):
    con = connect()
    c = con.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
    con.close()
    if not c: raise HTTPException(404, "no course")
    d = dict(c)
    for k in ("prereqs","objectives","syllabus","resources","activities","assessment"):
        d[k] = json.loads(d[k])
    return d

@app.get("/api/lesson")
def lesson(course_id:str, topic_index:int=0, model:str="local"):
    con = connect()
    c = con.execute("SELECT syllabus FROM courses WHERE id=?", (course_id,)).fetchone()
    con.close()
    if not c: raise HTTPException(404, "unknown course")
    if not (0 <= topic_index < len(json.loads(c[0]))):
        raise HTTPException(400, "topic_index out of range")
    return ai.lesson(course_id, topic_index, model)

@app.get("/api/quiz")
def quiz(course_id:str, topic_index:int=0, kind:str="quiz", n:int=5):
    con = connect()
    c = con.execute("SELECT * FROM courses WHERE id=?", (course_id,)).fetchone()
    con.close()
    if not c: raise HTTPException(404)
    if not (0 <= n <= 15):
        raise HTTPException(400, "n must be 0..15")
    if not (0 <= topic_index < len(json.loads(c["syllabus"]))):
        raise HTTPException(400, "topic_index out of range")
    # avoid duplicate questions: unique qid per (course,topic,kind)
    items = ai.quiz_items(c, topic_index, n, kind)
    seen = set(); uniq = []
    for it in items:
        if it["q"] in seen: continue
        seen.add(it["q"]); uniq.append(it)
    return uniq

@app.post("/api/exam/submit")
def exam_submit(body: ExamIn):
    """Score from a SERVER-DERIVED answer key. The client only sends qids + answers;
    anything resembling an answer key in the payload is ignored."""
    guard(body.uid)
    con = connect()
    c = con.execute("SELECT * FROM courses WHERE id=?", (body.course_id,)).fetchone()
    con.close()
    if not c:
        raise HTTPException(404, "unknown course")
    if body.kind not in ("quiz", "stage", "midterm", "final", "comprehensive"):
        raise HTTPException(400, "bad exam kind")
    if len(body.items) != len(body.answers) or not body.items:
        raise HTTPException(400, "items/answers length mismatch")
    if len(body.items) > 60:
        raise HTTPException(400, "too many items")

    topics = json.loads(c["syllabus"])
    score = 0.0; maxs = 0.0; rows = []
    for it, ans in zip(body.items, body.answers):
        qid = str(it.get("qid", ""))
        root = qid.split("#")[0]
        if root != body.course_id:
            raise HTTPException(400, f"qid {qid} does not belong to this course")
        try:
            ti = int(qid.split("#")[1])
        except (IndexError, ValueError):
            raise HTTPException(400, "malformed qid")
        if not (0 <= ti < len(topics)):
            raise HTTPException(400, "qid topic out of range")
        bank = {q["qid"]: q for q in ai.quiz_items(c, ti, 15, body.kind)}
        key = bank.get(qid)
        if key is None:
            raise HTTPException(400, f"unknown question {qid}")
        maxs += 1
        if key["type"] == "mcq":
            try:
                chosen = int(ans)
            except (TypeError, ValueError):
                chosen = -1
            ok = chosen == key["answer"] and 0 <= chosen < len(key["options"])
            score += 1 if ok else 0
            rows.append((qid, key["q"], key["options"][chosen] if 0 <= chosen < len(key["options"]) else str(ans),
                         1 if ok else 0, 1, "درست" if ok else "نادرست"))
        else:
            txt = str(ans)
            kws = key.get("keywords", [])
            hit = sum(1 for k in kws if k in txt) / max(1, len(kws))
            pts = round(hit * 1.0, 2)
            score += pts
            rows.append((qid, key["q"], txt, pts, 1, "پوشش کلیدواژه: " + str(round(hit * 100)) + "%"))
    pct = round(score / maxs * 100, 1) if maxs else 0
    con = connect()
    with con:
        cur = con.execute("INSERT INTO exams(user_id,course_id,kind,title,score,max_score,taken_at,details) VALUES(?,?,?,?,?,?,?,?)",
                          (body.uid, body.course_id, body.kind, body.title[:200], score, maxs,
                           datetime.datetime.now().isoformat(), json.dumps({"pct": pct}, ensure_ascii=False)))
        eid = cur.lastrowid
        con.executemany("INSERT INTO exam_answers(exam_id,qid,question,answer,score,max_score,feedback) VALUES(?,?,?,?,?,?,?)",
                        [(eid,) + r for r in rows])
        con.execute("INSERT INTO rewards(user_id,points,reason,at) VALUES(?,?,?,?)",
                    (body.uid, 10 if pct >= 60 else 3, f"exam {body.course_id}", datetime.datetime.now().isoformat()))
    con.commit(); con.close()
    weak = [r[1] for r in rows if r[3] < r[4]]
    return {"exam_id": eid, "pct": pct, "score": score, "max": maxs, "weak": weak}

@app.get("/api/transcript")
def transcript(uid:int, program_id:str):
    guard(uid); return grading.transcript(uid, program_id)

@app.post("/api/grade")
def grade(body: GradeIn):
    guard(body.uid)
    con = connect()
    row = con.execute("SELECT program_id FROM courses WHERE id=?", (body.course_id,)).fetchone()
    con.close()
    if not row:
        raise HTTPException(404, "unknown course")
    if row[0] != body.program_id:
        raise HTTPException(400, "course does not belong to this programme")
    try: grading.add_grade(body.uid, body.program_id, body.course_id, body.component,
                           float(body.score), float(body.max_score), body.term)
    except ValueError as e: raise HTTPException(400, str(e))
    return {"ok": True}

@app.get("/api/resources")
def resources(q:str="", program_id:str="", lang:str=""):
    con = connect()
    sql = "SELECT r.*, c.program_id FROM resources r LEFT JOIN courses c ON c.id=r.course_id WHERE 1=1"
    args = []
    if q:
        sql += " AND (r.title LIKE ? OR r.author LIKE ? OR r.publisher LIKE ? OR r.course_id LIKE ?)"
        args += [f"%{q}%"] * 4
    if program_id:
        sql += " AND c.program_id=?"; args.append(program_id)
    if lang:
        sql += " AND r.lang=?"; args.append(lang)
    rows = [dict(r) for r in con.execute(sql + " ORDER BY c.program_id, r.title", args)]
    con.close(); return rows

# ---------------- translation (FR-04) ----------------
@app.post("/api/translate/lesson")
def translate_lesson(body: TranslateLessonIn):
    """Translate a lecture-class lesson and persist it (cache) for offline reading."""
    if body.target not in ("fa", "ar", "en"):
        raise HTTPException(400, "target must be fa/ar/en")
    con = connect()
    c = con.execute("SELECT * FROM courses WHERE id=?", (body.course_id,)).fetchone()
    con.close()
    if not c:
        raise HTTPException(404, "unknown course")
    topics = json.loads(c["syllabus"])
    if not (0 <= body.topic_index < len(topics)):
        raise HTTPException(400, "topic_index out of range")
    lc = ai.lesson(body.course_id, body.topic_index)
    md = [f"# {c['title_fa']} — {topics[body.topic_index]}", ""]
    for p_ in lc["paragraphs"]:
        md.append(p_["text"])
        md.append("")
    doc = translate.translate_document("\n".join(md), body.target, title=f"{c['title_fa']} — {topics[body.topic_index]}")
    key = f"{body.course_id}#{body.topic_index}"
    con = connect()
    with con:
        con.execute("""INSERT INTO translations(lesson_key,target,blocks,block_count,coverage,engine,created_at)
                       VALUES(?,?,?,?,?,?,?)
                       ON CONFLICT(lesson_key) DO UPDATE SET blocks=excluded.blocks,
                       coverage=excluded.coverage, created_at=excluded.created_at""",
                    (key, body.target, json.dumps(doc["blocks"], ensure_ascii=False),
                     doc["block_count"], doc["terminology_coverage"], doc["engine"],
                     datetime.datetime.now().isoformat()))
    con.commit(); con.close()
    return doc


@app.get("/api/translate/lesson")
def get_translation(course_id: str, topic_index: int, target: str = "fa"):
    con = connect()
    row = con.execute("SELECT * FROM translations WHERE lesson_key=? AND target=?",
                      (f"{course_id}#{topic_index}", target)).fetchone()
    con.close()
    if not row:
        raise HTTPException(404, "no translation yet")
    return {"lesson_key": row["lesson_key"], "target": row["target"],
            "blocks": json.loads(row["blocks"]), "block_count": row["block_count"],
            "terminology_coverage": row["coverage"], "engine": row["engine"],
            "created_at": row["created_at"]}


@app.post("/api/translate/document")
def translate_document(body: TranslateDocIn):
    if body.target not in ("fa", "ar", "en"):
        raise HTTPException(400, "target must be fa/ar/en")
    if len(body.text) > 200_000:
        raise HTTPException(400, "document too large (200k chars max)")
    doc = translate.translate_document(body.text, body.target, title=body.title)
    doc["markdown"] = translate.render_markdown(doc)
    return doc


@app.get("/api/lexicon")
def list_lexicon(q: str = ""):
    con = connect()
    if q:
        rows = con.execute("SELECT * FROM lexicon_local WHERE term LIKE ? OR translation LIKE ?",
                           (f"%{q}%",) * 2).fetchall()
    else:
        rows = con.execute("SELECT * FROM lexicon_local ORDER BY id DESC").fetchall()
    con.close()
    return [dict(r) for r in rows]


@app.post("/api/lexicon")
def add_lexicon(body: LexiconIn):
    if not body.term.strip() or not body.translation.strip():
        raise HTTPException(400, "term and translation are required")
    con = connect()
    with con:
        con.execute("INSERT INTO lexicon_local(term,lang,translation,notes) VALUES(?,?,?,?)",
                    (body.term.strip(), body.lang, body.translation.strip(), body.notes))
        rid = con.execute("SELECT id FROM lexicon_local ORDER BY id DESC LIMIT 1").fetchone()[0]
    con.commit(); con.close()
    db.audit("lexicon.add", term=body.term)
    return {"id": rid}


@app.get("/api/glossary")
def glossary(q:str=""):
    con = connect()
    if q:
        rows = con.execute("SELECT * FROM glossary WHERE term_en LIKE ? OR term_fa LIKE ? OR term_ar LIKE ?",
                           (f"%{q}%",) * 3).fetchall()
    else:
        rows = con.execute("SELECT * FROM glossary").fetchall()
    con.close(); return [dict(r) for r in rows]

@app.get("/api/sim/list")
def sim_list(program_id:str):
    return labs.list_scenarios(program_id)

@app.get("/api/sim/steps")
def sim_steps(program_id: str, scenario_id: str):
    sc = next((s for s in labs.SCENARIOS.get(program_id, []) if s["id"] == scenario_id), None)
    if not sc:
        raise HTTPException(404, "no scenario")
    return {"title": sc["title"], "brief": sc["brief"],
            "steps": [{"q": s["q"], "options": s["options"]} for s in sc["steps"]]}


@app.post("/api/sim/run")
def sim_run(body: SimIn):
    guard(body.uid)
    sc = next((x for x in labs.SCENARIOS.get(body.program_id, []) if x["id"] == body.scenario_id), None)
    if not sc:
        raise HTTPException(404, "no scenario")
    if len(body.answers) != len(sc["steps"]):
        raise HTTPException(400, "answers must cover every step")
    for a in body.answers:
        try: ai_ = int(a)
        except (TypeError, ValueError): raise HTTPException(400, "answers must be integers")
        if not (0 <= ai_ < 4):
            raise HTTPException(400, "answer index out of range")
    try: return labs.run_scenario(body.uid, body.program_id, body.scenario_id, body.answers)
    except (KeyError, ValueError) as e: raise HTTPException(400, str(e))

@app.post("/api/oral/start")
def oral_start(body: dict):
    guard(int(body.get("uid") or 0))
    con = connect()
    ok = con.execute("SELECT 1 FROM courses WHERE id=?", (body.get("course_id"),)).fetchone()
    con.close()
    if not ok: raise HTTPException(404, "unknown course")
    try: return labs.oral_start(body["uid"], body["course_id"], body.get("kind", "defense"))
    except KeyError as e: raise HTTPException(404, str(e))

@app.post("/api/oral/finish")
def oral_finish(body: OralFinish):
    guard(body.uid)
    if not body.transcript.strip():
        raise HTTPException(400, "empty transcript")
    return labs.oral_finish(body.uid, body.course_id, body.kind, body.transcript, body.questions,
                            body.answers if body.answers is not None else None)

@app.get("/api/defence/semesters")
def defence_semesters(uid: int, program_id: str):
    guard(uid)
    return labs.semester_status(uid, program_id)


@app.post("/api/defence/start")
def defence_start(body: dict):
    uid = guard(body.get("uid"))
    try:
        return labs.comprehensive_defence(uid, body.get("program_id"), body.get("semester"))
    except (KeyError, ValueError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/defence/finish")
def defence_finish(body: dict):
    uid = guard(body.get("uid"))
    if not str(body.get("transcript", "")).strip():
        raise HTTPException(400, "empty transcript")
    pid = body["program_id"]; sem = int(body.get("semester") or 1)
    g = labs.oral_finish(uid, f"{pid}:SEM{sem}", "comprehensive", body["transcript"],
                         body["questions"], body.get("answers"),
                         extra={"program_id": pid, "semester": sem})
    return g


@app.get("/api/ai/models")
def ai_models():
    st = llm.status()
    return {"models": ai.MODELS, "ollama_available": ai.ollama_alive(), "default": "auto",
            "engine": st}


@app.post("/api/ai/install")
def ai_install(body: dict):
    """Register a GGUF file the user already has on this device."""
    path = body.get("path")
    if not isinstance(path, str) or not path.strip():
        raise HTTPException(400, "path must be a non-empty string")
    try:
        return llm.install_model(path)
    except FileNotFoundError:
        raise HTTPException(404, "file not found")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/ai/chat")
def ai_chat(body: dict):
    q = (body.get("q") or "").strip()
    if not q:
        raise HTTPException(400, "empty question")
    if len(q) > 2000:
        raise HTTPException(400, "question too long")
    text, src = llm.generate(q, max_tokens=int(body.get("max_tokens") or 400))
    if text is None:
        return {"answer": None, "engine": "none",
                "note": "مدل زبانی نصب نیست. از صفحه هوش مصنوعی یک مدل را نصب کنید."}
    return {"answer": text, "engine": src,
            "warning": "این پاسخ توسط یک مدل کوچک روی دستگاه تولید شده است و ممکن است نادرست باشد. "
                       "برای آمادگی آزمون، به منبع اصلی و متن درس تکیه کنید."}

@app.get("/api/backup")
def do_backup():
    return db.backup("manual")

@app.get("/api/backups")
def backups():
    files = db.list_backups()
    out = []
    for f in files:
        sc = db.BACKUP_DIR / (f.name + ".sha256")
        out.append({"path": str(f), "size": f.stat().st_size, "name": f.name,
                    "sha256": sc.read_text().strip() if sc.exists() else None})
    return out

@app.post("/api/restore")
def do_restore(body: RestoreIn):
    """`path` is treated as a backup FILE NAME, never as a filesystem path."""
    try: return db.restore(body.path)
    except FileNotFoundError: raise HTTPException(404, "backup not found")
    except ValueError as e: raise HTTPException(400, str(e))


@app.get("/api/backup/export")
def backup_export(dest: str = ""):  # noqa: D401
    try: return db.export_backup(dest or None)
    except OSError as e: raise HTTPException(400, str(e))


@app.post("/api/backup/import")
def backup_import(body: RestoreIn):
    try: return db.import_backup(body.path)
    except FileNotFoundError: raise HTTPException(404, "file not found")
    except ValueError as e: raise HTTPException(400, str(e))

@app.get("/api/audit")
def audit_tail(n:int=80):
    n = max(1, min(n, 500))
    if not db.AUDIT.exists(): return []
    return db.AUDIT.read_text(encoding="utf-8").splitlines()[-n:]

# assignments
@app.get("/api/assignments")
def list_asg(uid:int, course_id:str=""):
    guard(uid)
    con = connect()
    sql = "SELECT * FROM assignments WHERE user_id=?"; a = [uid]
    if course_id: sql += " AND course_id=?"; a.append(course_id)
    rows = [dict(r) for r in con.execute(sql + " ORDER BY id DESC", a)]
    con.close(); return rows

@app.post("/api/assignments")
def add_asg(body: AsgIn):
    guard(body.uid)
    con = connect()
    with con:
        con.execute("INSERT INTO assignments(user_id,course_id,title,kind,status,due) VALUES(?,?,?,?,?,?)",
                    (body.uid, body.course_id, body.title, body.kind, "todo", body.due))
        aid = con.execute("SELECT id FROM assignments ORDER BY id DESC LIMIT 1").fetchone()[0]
    con.close(); return {"id": aid}

@app.post("/api/assignments/{aid}/submit")
def submit_asg(aid: int, body: AsgScore, uid: int = 0):
    guard(uid)
    if not (body.max_score > 0 and 0 <= body.score <= body.max_score):
        raise HTTPException(400, "score must satisfy 0 <= score <= max_score")
    con = connect()
    row = con.execute("SELECT id, user_id FROM assignments WHERE id=?", (aid,)).fetchone()
    if not row:
        con.close(); raise HTTPException(404, "assignment not found")
    if row["user_id"] != uid:
        con.close(); raise HTTPException(403, "not your assignment")
    with con:
        con.execute("UPDATE assignments SET status='submitted',score=?,max_score=? WHERE id=? AND user_id=?",
                    (body.score, body.max_score, aid, uid))
    con.close(); return {"ok": True}

# static (must be last)
if WEB.exists():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    @app.get("/{path:path}")
    def spa(path: str):
        # Unknown API routes must answer JSON 404, not the SPA HTML shell.
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "unknown API route")
        f = WEB / path
        if f.is_file(): return FileResponse(f)
        return FileResponse(WEB / "index.html")
