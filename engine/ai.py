"""Offline-first AI layer.

Two backends:
  * 'local'  — deterministic, rule-based lecturer/examiner built ONLY from the
               installed curriculum (works with zero network, zero GPU).
  * 'ollama' — optional bridge to a locally running model (e.g. qwen2.5:3b);
               used only if the user enables it AND the endpoint answers.
Every generated text is tagged `generated_by` so it can never be confused with
the primary source.
"""
import json, re, urllib.request, os
from engine.db import connect

OLLAMA = os.environ.get("PU_OLLAMA", "http://127.0.0.1:11434")
MODELS = [{"id": "local", "name": "موتور محلی درون‌برنامه (بدون نیاز به اینترنت)", "approx_mb": 0},
          {"id": "qwen2.5:0.5b", "name": "Qwen2.5 0.5B (سبک ~400MB)", "approx_mb": 400},
          {"id": "qwen2.5:3b", "name": "Qwen2.5 3B (~2GB, نیاز به Ollama)", "approx_mb": 2000},
          {"id": "llama3.2:3b", "name": "Llama 3.2 3B (~2GB, نیاز به Ollama)", "approx_mb": 2000}]


def ollama_alive():
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def _ollama(model, prompt, system):
    body = json.dumps({"model": model, "prompt": prompt, "system": system, "stream": False}).encode()
    req = urllib.request.Request(OLLAMA + "/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())["response"]


def lesson(course_id, topic_index, model="auto"):
    con = connect()
    c = con.execute("SELECT * FROM courses WHERE id=?", (course_id,)).fetchone()
    con.close()
    if not c:
        raise KeyError(course_id)
    topics = json.loads(c["syllabus"]); objs = json.loads(c["objectives"]); res = json.loads(c["resources"])
    topic = topics[topic_index]
    base = _local_lesson(c, topic, topic_index, topics, objs, res)

    # A real on-device model, when the user has installed one.
    from engine import llm
    prev = topics[topic_index - 1] if topic_index > 0 else "—"
    prompt = (f"درس: {c['title_fa']} ({c['title_en']})\nمبحث امروز: {topic}\nمبحث پیشین: {prev}\n"
              f"اهداف یادگیری: {'؛ '.join(objs[:3])}\n\n"
              "یک درس کلاسی فارسی بنویس با این ساختار و بدون شماره‌گذاری اضافی:\n"
              "۱) توضیح مفهوم با زبان ساده\n۲) یک مثال واقعی\n۳) یک اشتباه رایج\n"
              "در پایان یک پرسش کوتاه برای سنجش فهم بنویس. حداکثر ۳۵۰ واژه.")
    text, src = llm.generate(prompt)
    if text:
        base["paragraphs"] = [{"kind": "ai-model", "text": text}]
        _m = llm.active_model()
        base["generated_by"] = f"llama:{_m.name if _m else 'model'}"
        base["ai_note"] = "این متن با مدل زبانی روی همین دستگاه تولید شد؛ بررسی علمی آن با مطالعه منبع اصلی است."
        return base

    if model not in ("local", "auto") and ollama_alive():
        try:
            ai_text = _ollama(model, prompt, "تو استادی دلسوز و دقیق هستی. فقط فارسی روان بنویس.")
            base["paragraphs"].append({"kind": "ai-draft", "text": ai_text})
            base["generated_by"] = model
            return base
        except Exception as e:
            base["ai_error"] = str(e)

    base["generated_by"] = "curriculum"
    base["ai_note"] = ("مدل زبانی روی دستگاه نصب نیست؛ این متن از سرفصل درس ساخته شده است. "
                       "برای تولید متن با هوش مصنوعی، از صفحه «هوش مصنوعی» یک مدل GGUF نصب کنید.")
    return base


def _local_lesson(c, topic, i, topics, objs, res):
    prev = topics[i - 1] if i > 0 else None
    nxt = topics[i + 1] if i + 1 < len(topics) else None
    paras = [
        {"kind": "framework", "text": f"این جلسه بخش {i+1} از {len(topics)} از درس «{c['title_fa']}» است. "
         + (f"پیش از این با «{prev}» آشنا شدیم؛ آن پایه را در ذهن مرور کنید." if prev else "این نخستین جلسه درس است.")},
        {"kind": "definition", "text": f"مبحث «{topic}» را در چهار گام می‌فهمیم: تعریف دقیق، عناصر سازنده، مثال واقعی و اشتباه رایج."},
        {"kind": "example", "text": f"مثال کاربردی: یک مورد واقعی از رشته را در نظر بگیرید که در آن «{topic}» تعیین‌کننده باشد؛ "
         f"ابتدا مسئله را به اجزا بشکنید و سپس هر جزء را با هدف یادگیری «{objs[i % len(objs)]}» تطبیق دهید."},
        {"kind": "pitfall", "text": f"اشتباه رایج: حفظ کردن عبارت «{topic}» بدون توانایی توضیح آن با مثال. "
         "در آزمون شفاهی اگر نتوانید یک مثال مستقل بسازید، نمره تکرار مطلب حساب نمی‌شود."},
        {"kind": "check", "text": (f"پرسش پایان جلسه: چگونه «{topic}» را با «{nxt}» پیوند می‌دهید؟" if nxt
                                   else f"پرسش پایان جلسه: سه کاربرد مستقل برای «{topic}» ذکر کنید.")},
    ]
    return {"course_id": c["id"], "topic": topic, "topic_index": i, "paragraphs": paras,
            "objectives": objs, "sources": [r for r in [{"title": x["t"], "url": x["url"]} for x in res]],
            "disclaimer": "این متن «کلاس استاد» است، نه منبع اصلی. منبع اصلی در بخش کتابخانه دیده می‌شود.",
            "generated_by": "local", "quiz": [q for q in quiz_items(c, i, 3)]}


def quiz_items(c, topic_index, n=5, kind="quiz"):
    """Delegate to the multi-choice bank (engine.quizbank).

    The bank guarantees: distractors come from the same course domain, the
    correct index is derived from a hash (not constant), and every item is
    unique within a request.
    """
    from engine import quizbank
    topics = json.loads(c["syllabus"])
    if not (0 <= topic_index < len(topics)):
        raise IndexError("topic_index out of range")
    items = quizbank.topic_pairs(c["id"], topics, topic_index)
    if kind in ("midterm", "final"):
        # exams add one cross-topic synthesis item
        items = items + [{"qid": f"{c['id']}#{topic_index}#{kind}-syn",
                          "type": "descriptive",
                          "q": f"تبیین کنید «{topics[topic_index]}» چگونه با سایر مباحث درس «{c['title_fa']}» "
                               f"در یک تحلیل واحد پیوند می‌خورد؛ یک مثال و یک محدودیت ذکر کنید.",
                          "answer": 0, "keywords": [topics[topic_index]]}]
    return items[:max(1, min(n, 15))]
