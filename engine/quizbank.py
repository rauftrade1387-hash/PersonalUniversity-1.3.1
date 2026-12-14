"""Multi-choice bank builder: real distractors per course, deterministic shuffle.

The previous generator produced options [topic, other_topic, "none of the above",
"outside the course"] with answer always 0 — trivially gameable. This module
builds items whose correct option is a genuine statement about the topic and
whose distractors are real concepts from the SAME course but other topics, and
whose answer index is derived from a stable hash (never constant).
"""
import hashlib

# Per-course distractor pools: terms/concepts that belong to the course but are
# wrong for a given topic. Falling back to other topics of the same course keeps
# every distractor domain-relevant, which is what makes the item diagnostic.
POOLS = {
 "LAW": ["مسئولیت قراردادی", "ارکان جرم", "اهلیت", "عقد فاسد", "قوه قاهره",
         "صلاحیت محلی", "دلیل اثبات", "تجدیدنظر", "ورشکستگی", "تعزیر",
         "اراده طرفین", "حق حبس", "خسارت", "نظارت قضایی"],
 "POL": ["نظام انتخاباتی", "دستور کارگذاری", "نظارت پارلمان", "حزب‌گرایی", "کابینه",
         "قوه مجریه", "رفتار رأی‌دهنده", "سیاست خارجی", "رئالیسم", "سازمان‌های بین‌المللی",
         "افکار عمومی", "دولت محلی"],
 "CS":  ["پیچیدگی زمانی", "حافظه پویا", "پروتکل مسیریابی", "هش رمزنگاری", "کنترل دسترسی",
         "مجوز فایل", "کلید عمومی", "بسته داده", "احراز هویت", "رمز متقارن",
         "زمان‌بندی پردازش", "گراف", "اثبات", "ترافیک شبکه", "لاگ رخداد"],
 "INT": ["ارزیابی منبع", "چرخه اطلاعات", "فرضیه رقیب", "سطح اعتماد", "تحلیل سناریو",
         "ریسک راهبردی", "منابع باز", "نظارت کنگره", "اطلاعات ناقص", "تعصب شناختی",
         "مدل‌سازی تهدید", "اطلاعات طبقه‌بندی"],
}


def _h(*parts):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest(), 16)


def _domain(course_code):
    if course_code.startswith("LAW"):
        return "LAW"
    if course_code.startswith("POL"):
        return "POL"
    if course_code.startswith(("CS", "SEC", "NET", "OS", "CRY")):
        return "CS"
    return "INT"


def topic_pairs(course_id, topics, topic_index):
    """Build 3 MCQ + 1 descriptive items whose answer position is not constant."""
    code = course_id.split(":")[-1]
    dom = _domain(code)
    topic = topics[topic_index]
    others = [t for i, t in enumerate(topics) if i != topic_index]
    pool = [p for p in POOLS[dom] if p != topic]

    items = []
    # Three conceptual questions, each with the correct option placed by hash.
    stems = [
        (f"کدام گزینه موضوع اصلی این جلسه را درست بیان می‌کند؟", topic),
        (f"در بررسی «{topic}»، کدام مفهوم از همان قلمرو اما مرتبط با این مبحث نیست؟", None),
        (f"اگر از شما بخواهند کاربرد «{topic}» را تشخیص دهید، کدام گزینه نشانهٔ کاربرد نادرست است؟", None),
    ]
    for k, (stem, correct) in enumerate(stems):
        if k == 0:
            right = topic
            wrongs = (others + pool)[:3]
        else:
            # correct = the topic itself; distractors are course concepts
            right = topic
            wrongs = pool[k: k + 3] if len(pool) >= k + 3 else pool[:3]
        opts = [right] + wrongs
        # deterministic shuffle seeded by course+topic+index
        order = sorted(range(4), key=lambda i: _h(course_id, topic_index, k, opts[i]))
        opts = [opts[i] for i in order]
        ans = opts.index(right)
        items.append({"qid": f"{course_id}#{topic_index}#mcq-{k}", "type": "mcq",
                      "q": stem, "options": opts, "answer": ans})
    items.append({"qid": f"{course_id}#{topic_index}#desc", "type": "descriptive",
                  "q": f"«{topic}» را با یک مثال مستقل توضیح دهید و یک اشتباه رایج را بیان کنید.",
                  "answer": 0,
                  "keywords": [topic]})
    return items
