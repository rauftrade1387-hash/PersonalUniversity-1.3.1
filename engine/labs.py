import json, datetime, statistics
from engine.db import connect, audit
from engine import ai

SCENARIOS = {
 "syrian-law": [
  {"id":"SL-S1","title":"پرونده قرارداد فروش ملک","brief":"خریدار و فروشنده بر سر صحت وکالت‌نامه اختلاف دارند. شما وکیل شاکی‌اید.",
   "steps":[{"q":"اولین قدم بررسی چیست؟","options":["بررسی اهلیت طرفین و وکالت‌نامه","محاسبه خسارت","اعلام حکم"],"answer":0},
            {"q":"قانون حاکم بر اسباب اقامه دعوا؟","options":["قانون مدنی 1949","قانون الجزاء","قانون العمل"],"answer":0},
            {"q":"دادگاه صالح بر اساس چه معیار؟","options":["ارزش و محل اقامت","تعداد شهود","ملیت وکیل"],"answer":0}]},
  {"id":"SL-S2","title":"شبیه‌سازی دادرسی کیفری","brief":"تحقیقات مقدماتی با نقض حقوق متهم انجام شده است.",
   "steps":[{"q":"حق دفاع متهم در کدام مرحله نقض شده؟","options":["تحقیقات مقدماتی","اجرا","اعلام حکم"],"answer":0},
            {"q":"مطالبه بازرسی پرونده بر اساس؟","options":["قانون اصول المحاکمات","قانون تجارت","قانون مدنی"],"answer":0}]}],
 "british-politics": [
  {"id":"BP-S1","title":"بحران مسکن و تصمیم دولت","brief":"دولت باید بین کنترل اجاره و ساخت مسکن عمومی یکی را برگزیند.",
   "steps":[{"q":"اولین مرحله چرخه سیاست‌گذاری؟","options":["دستور کارگذاری","ارزیابی","اجرا"],"answer":0},
            {"q":"ذی‌نفعان اصلی؟","options":["مستأجران، مالکان، شهرداری‌ها","فقط بانک‌ها","فقط رسانه"],"answer":0}]},
  {"id":"BP-S2","title":"تحلیل یک انتخابات عمومی","brief":"با داده‌های risultati یک انتخابات محلی، رفتار رای‌دهنده را تحلیل کنید.",
   "steps":[{"q":"شاخص کلیدی رفتار انتخاباتی؟","options":["نوسان رای بین احزاب","قیمت بنزین","تعداد کاندیدا"],"answer":0},
            {"q":"نظام انتخاباتی UK غالباً؟","options":["اکثریتی تک‌نماینده","تناسبی فهرستی","ترکیبی"],"answer":0}]}],
 "us-cyber": [
  {"id":"CY-S1","title":"تحلیل رخداد: لاگ ورود ناموفق","brief":"در محیط آزمایشگاه، افزایش ورودهای ناموفق به یک سرویس دیده می‌شود.",
   "steps":[{"q":"این الگو نشانه چیست؟","options":["حمله guessing رمز","خرابی دیسک","کندی CPU"],"answer":0},
            {"q":"اولین اقدام پاسخ به رخداد؟","options":["جمع‌آوری شواهد و ایزوله‌کردن","حذف کامل دیسک","خاموش کردن کل شرکت"],"answer":0},
            {"q":"مستندسازی با کدام استاندارد؟","options":["NIST SP 800-61","ISO 9001","RFC 1918"],"answer":0}]},
  {"id":"CY-S2","title":"آزمون رمزنگاری: شکست تکرار","brief":"در محیط ایزوله روی داده آزمایشی، رمز قدیمی تکرار بلاک را تحلیل کنید.",
   "steps":[{"q":"چرا ECB ناامن است؟","options":["الگوهای تکراری را افشا می‌کند","کلید را کوتاه می‌کند","سرعت را کاهش می‌دهد"],"answer":0},
            {"q":"جایگزین امن؟","options":["AES-GCM","ROT13","Base64"],"answer":0}]}],
 "us-intel": [
  {"id":"IN-S1","title":"ارزیابی اعتبار منبع","brief":"دو منبع درباره یک رویداد بین‌المللی ادعاهای ناسازگار دارند.",
   "steps":[{"q":"اولین معیار ارزیابی منبع؟","options":["مستقل بودن و امکان راستی‌آزمایی","روان‌بودن متن","تعداد بازدید"],"answer":0},
            {"q":"تکنیک تحلیل رقیب؟","options":["تحلیل فرضیه‌های رقیب (ACH)","جمع زدن آمار","نظرسنجی خیابانی"],"answer":0}]},
  {"id":"IN-S2","title":"ارزیابی تهدید راهبردی — تحلیل ریسک","brief":"با اطلاعات ناقص، ارزیابی احتمال یک تهدید راهبردی را بنویسید.",
   "steps":[{"q":"در عدم قطعیت چه می‌کنیم؟","options":["بیان احتمال با بازه و شواهد","حذف گزارش","انتخاب حدس نهایی قطعی"],"answer":0},
            {"q":"خروجی استاندارد؟","options":["ارزیابی با سطوح اعتماد","مقاله خبری","توییت"],"answer":0}]}
 ]
}


def list_scenarios(pid):
    return [{"id": s["id"], "title": s["title"], "brief": s["brief"], "steps": len(s["steps"])}
            for s in SCENARIOS.get(pid, [])]


def run_scenario(uid, pid, sid, answers):
    sc = next((s for s in SCENARIOS.get(pid, []) if s["id"] == sid), None)
    if not sc:
        raise KeyError(sid)
    if len(answers) != len(sc["steps"]):
        raise ValueError("all steps must be answered")
    correct = 0; detail = []
    for i, step in enumerate(sc["steps"]):
        ok = int(answers[i]) == step["answer"]
        correct += ok
        detail.append({"q": step["q"], "chosen": step["options"][int(answers[i])],
                       "correct": step["options"][step["answer"]], "ok": ok})
    score = round(correct / len(sc["steps"]) * 100, 1)
    con = connect()
    with con:
        con.execute("INSERT INTO sim_results(user_id,program_id,scenario_id,score,max_score,details,at) VALUES(?,?,?,?,?,?,?)",
                    (uid, pid, sid, score, 100, json.dumps(detail, ensure_ascii=False), datetime.datetime.now().isoformat()))
        con.execute("INSERT INTO rewards(user_id,points,reason,at) VALUES(?,?,?,?)",
                    (uid, 15 if score >= 60 else 5, f"sim {sid}", datetime.datetime.now().isoformat()))
    con.commit(); con.close()
    audit("sim.run", uid=uid, sid=sid, score=score)
    return {"score": score, "detail": detail, "saved": True}


# ---------------- Oral examiner ----------------
DEVICE_PHRASES = ["همیشه", "قطعا", "مطمئنا", "بدون شک", "همه‌جا", "فقط همین"]


def oral_start(uid, course_id, kind="defense"):
    con = connect()
    c = con.execute("SELECT * FROM courses WHERE id=?", (course_id,)).fetchone()
    con.close()
    if not c:
        raise KeyError(course_id)
    topics = json.loads(c["syllabus"])
    questions = []
    for i, t in enumerate(topics[:5]):
        questions.append({"qn": i + 1, "topic": t,
                          "q": f"«{t}» را با مثال توضیح دهید و ارتباط آن با مبحث قبلی را بگویید."})
    questions.append({"qn": len(questions) + 1, "topic": topics[0],
                      "q": f"اگر بگویم «{topics[0]}» در همه موارد یکسان است، چطور استدلال می‌کنید؟"})

    # With a real model on the device, add probing follow-ups that a fixed
    # template cannot write: they target the *specific* topic, not a generic stem.
    from engine import llm
    gen, src = llm.generate(
        f"درس «{c['title_fa']}». مباحث: {'، '.join(topics[:4])}.\n"
        "سه پرسش شفاهی دشوار بنویس که فهم واقعی را می‌سنجد (نه حفظ): یکی سناریویی، "
        "یکی درخواست مثال نقض، یکی مقایسه دو مبحث. هر پرسش در یک خط.", max_tokens=260)
    if gen:
        for line in [x.strip(" -•\t") for x in gen.splitlines() if len(x.strip()) > 15][:3]:
            questions.append({"qn": len(questions) + 1, "topic": topics[0], "q": line,
                              "generated_by": src})
    return {"session_course": course_id, "kind": kind, "topics": topics, "questions": questions,
            "examiner": "llama" if gen else "template"}


REASON = ["چون", "زیرا", "بنابراین", "در نتیجه", "دلیل", "به این علت"]
EXAMPLE = ["مثال", "برای نمونه", "به عنوان نمونه", "مثلاً", "مانند"]
ABS = ["همیشه", "قطعاً", "مطمئناً", "بدون شک", "همه‌جا", "فقط همین", "هرگز"]


def _kw(topic_text):
    """Key terms of a topic, ignoring stopwords, so coverage is meaningful."""
    stop = {"و", "را", "از", "به", "در", "با", "که", "این", "آن", "برای", "یا", "یک", "های", "شود", "است"}
    toks = [t.strip("«»()،,.") for t in topic_text.replace("/", " ").split()]
    return [t for t in toks if len(t) > 2 and t not in stop]


def oral_grade(answers, questions):
    """Per-answer rubric. `answers` is a list aligned with `questions`.

    Score = mean over questions of {concept coverage 0..50, example 0..20,
    causal reasoning 0..20, substantive length 0..10}, minus an absolutism
    penalty. An empty or off-topic answer scores 0 for that question — you can
    no longer clear 90 by repeating "مثال چون".
    """
    per_q = []
    for ans, q in zip(answers, questions):
        text = (ans or "").strip()
        words = text.split()
        if len(words) < 4:
            per_q.append({"q": q["q"], "score": 0, "note": "پاسخ خالی یا ناکافی"})
            continue
        kws = _kw(q.get("topic") or q["q"])
        hit = sum(1 for k in kws if k in text)
        cover = min(50, round(hit / max(1, min(4, len(kws))) * 50))
        ex = 20 if any(m in text for m in EXAMPLE) else 0
        re = 20 if any(m in text for m in REASON) else 0
        sub = min(10, round(len(words) / 5))
        pen = min(20, sum(text.count(a) for a in ABS) * 5)
        sc = max(0, min(100, cover + ex + re + sub - pen))
        # repeating the same filler many times is not substance
        uniq = len(set(words)) / len(words)
        if uniq < 0.35:
            sc = round(sc * 0.5)
            note = "تکرار زیاد و تنوع واژگانی کم"
        else:
            note = "خوب" if sc >= 70 else "نیازمند تکمیل"
        per_q.append({"q": q["q"], "score": round(sc, 1), "coverage_terms": hit, "note": note})
    if not per_q:
        return {"score": 0, "max_score": 100, "per_question": [], "feedback": ["هیچ پاسخی ثبت نشد."]}
    score = round(sum(p["score"] for p in per_q) / len(per_q), 1)
    fb = []
    weak = [p for p in per_q if p["score"] < 60]
    if weak:
        fb.append(f"{len(weak)} پاسخ زیر حد قبولی بود؛ همان مباحث را بازخوانی کنید.")
    if score >= 85:
        fb.append("تسلط خوب؛ آماده دفاع هستید.")
    elif score >= 65:
        fb.append("تسلط متوسط؛ مرور مباحث کم‌پوشش توصیه می‌شود.")
    else:
        fb.append("تسلط ناکافی.")
    return {"score": score, "max_score": 100, "per_question": per_q, "feedback": fb,
            "has_example": any(any(m in (a or "") for m in EXAMPLE) for a in answers),
            "has_reason": any(any(m in (a or "") for m in REASON) for a in answers)}


def comprehensive_defence(uid, program_id, semester=None):
    """End-of-semester comprehensive oral defence spanning EVERY course of that
    semester (FR-08). Questions are drawn from real syllabus topics and tagged
    with the course they come from; grading uses the same per-answer rubric."""
    con = connect()
    prog = con.execute("SELECT * FROM programs WHERE id=?", (program_id,)).fetchone()
    if not prog:
        raise KeyError(program_id)
    courses = [dict(r) for r in con.execute(
        "SELECT * FROM courses WHERE program_id=? ORDER BY semester_no,code", (program_id,))]
    if not courses:
        raise ValueError("programme has no courses")
    semester = semester or min(c["semester_no"] for c in courses)
    block = [c for c in courses if c["semester_no"] == semester]
    if not block:
        raise ValueError(f"no courses in semester {semester}")
    questions = []
    for c in block:
        topics = json.loads(c["syllabus"])
        done = con.execute("SELECT COUNT(*) FROM study_days WHERE user_id=? AND course_id=? AND status='done'",
                           (uid, c["id"])).fetchone()[0]
        # ask about studied topics first; if none studied, ask the opening topic
        idx = min(done, len(topics) - 1) if done else 0
        questions.append({"course_id": c["id"], "course_title": c["title_fa"], "topic": topics[idx],
                          "q": f"[{c['title_fa']}] «{topics[idx]}» را تحلیل کنید: عناصر، یک مثال و یک محدودیت را بگویید."})
        if len(topics) > 2:
            questions.append({"course_id": c["id"], "course_title": c["title_fa"], "topic": topics[1],
                              "q": f"[{c['title_fa']}] «{topics[1]}» چگونه با «{topics[0]}» پیوند دارد؟"})
    questions.append({"course_id": None, "course_title": "فراگیر", "topic": "سنتز",
                      "q": "یک مسئله واقعی را انتخاب کنید و نشان دهید چگونه مفاهیم این ترم را برای حل آن به کار می‌برید."})
    con.close()
    for i, q in enumerate(questions, 1):
        q["qn"] = i
    return {"kind": "comprehensive", "program_id": program_id, "program_title": prog["title_fa"],
            "semester": semester, "courses": [c["code"] for c in block],
            "course_count": len(block), "questions": questions}


def semester_status(uid, program_id):
    """Which semesters are closeable: every course in them has all topics done."""
    con = connect()
    courses = [dict(r) for r in con.execute("SELECT * FROM courses WHERE program_id=?", (program_id,))]
    out = {}
    for c in courses:
        n = len(json.loads(c["syllabus"]))
        done = con.execute("SELECT COUNT(*) FROM study_days WHERE user_id=? AND course_id=? AND status='done'",
                           (uid, c["id"])).fetchone()[0]
        sem = out.setdefault(c["semester_no"], {"semester": c["semester_no"], "total": 0, "done": 0, "courses": []})
        sem["total"] += n
        sem["done"] += min(done, n)
        sem["courses"].append({"course_id": c["id"], "code": c["code"], "title": c["title_fa"],
                               "done": min(done, n), "total": n, "complete": done >= n})
    defences = {r[0] for r in con.execute(
        "SELECT DISTINCT json_extract(report,'$.semester') FROM oral_sessions WHERE user_id=? AND course_id LIKE ? "
        "AND kind='comprehensive'", (uid, program_id + ":%"))}
    con.close()
    res = []
    for k in sorted(out):
        s_ = out[k]
        s_["pct"] = round(s_["done"] / s_["total"] * 100, 1) if s_["total"] else 0
        s_["closeable"] = s_["done"] >= s_["total"]
        s_["defended"] = k in defences
        res.append(s_)
    return {"program_id": program_id, "semesters": res}


def oral_finish(uid, course_id, kind, transcript, questions, answers=None, extra=None):
    answers = answers if answers is not None else [transcript]
    g = oral_grade(answers, questions)
    con = connect()
    with con:
        con.execute("INSERT INTO oral_sessions(user_id,course_id,kind,transcript,score,max_score,report,at) VALUES(?,?,?,?,?,?,?,?)",
                    (uid, course_id, kind, transcript, g["score"], 100,
                     json.dumps({"rubric": g, "generated_by": "local-rubric",
                                 **(extra or {})}, ensure_ascii=False),
                     datetime.datetime.now().isoformat()))
    con.commit(); con.close()
    audit("oral.finish", uid=uid, course=course_id, score=g["score"])
    return g
