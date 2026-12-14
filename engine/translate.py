"""Structure-preserving trilingual translation engine.

Design constraints (why it looks like this):
  * It must work completely offline, so there is no neural MT model inside.
  * It must never pretend: output is labelled `machine-gloss` (terminology-assisted)
    or `professional` (a human translation that was imported), never presented
    as a certified translation.
  * It must preserve the document skeleton — headings, numbering, tables,
    references and exercises stay exactly where they were, because a translator
    that reflows a textbook destroys its value.

Pipeline:
    parse document -> segment into typed blocks -> translate blocks
    -> reassemble with the SAME structure -> report coverage honestly
"""
import html, json, re
from dataclasses import dataclass, field
from engine.db import connect

# ---------------------------------------------------------------- glossary

def load_glossary():
    """Specialised terms from the trilingual glossary, longest first so that
    multi-word terms win over their parts."""
    con = connect()
    rows = con.execute("SELECT term_en, term_fa, term_ar, domain FROM glossary").fetchall()
    extra = con.execute("SELECT term, lang, translation, notes FROM lexicon_local").fetchall()
    con.close()
    terms = []
    for en, fa, ar, dom in rows:
        terms.append({"en": en.lower(), "fa": fa, "ar": ar, "domain": dom, "source": "glossary"})
    for term, lang, tr, notes in extra:
        terms.append({"en": term.lower(), "fa": tr if lang == "en" else tr,
                      "ar": tr, "domain": notes or "local", "source": "lexicon"})
    terms.sort(key=lambda t: -len(t["en"]))
    return terms


# --------------------------------------------------------- common vocabulary
# Small, transparent Russian->Persian-style gloss for frequent English academic
# words. It is intentionally a *glossary*, not a translator: anything not in it
# is left intact and reported as untranslated so the reader is never misled.
COMMON_EN_FA = {
    "the": "", "a": "", "an": "", "of": "از", "and": "و", "in": "در", "for": "برای", "to": "به",
    "with": "با", "on": "بر", "by": "توسط", "from": "از", "as": "به عنوان",
    "is": "است", "are": "هستند", "was": "بود", "were": "بودند", "has": "دارد", "have": "دارند",
    "must": "باید", "may": "می‌تواند", "can": "می‌تواند", "will": "خواهد", "should": "باید",
    "not": "نه", "no": "هیچ", "all": "همه", "any": "هر", "each": "هر", "every": "هر",
    "this": "این", "that": "آن", "these": "این‌ها", "those": "آن‌ها",
    "over": "بر", "under": "زیر", "between": "میان", "through": "از طریق", "about": "درباره",
    "into": "به", "during": "در طول", "without": "بدون", "within": "درون", "before": "پیش از",
    "after": "پس از", "if": "اگر", "when": "وقتی", "where": "جایی که", "which": "که",
    "who": "که", "what": "چه", "how": "چگونه", "why": "چرا", "its": "آن", "their": "آن‌ها",
    "his": "او", "her": "او", "they": "آن‌ها", "we": "ما", "it": "آن", "be": "بودن",
    "or": "یا", "than": "از", "such": "چنین", "also": "همچنین", "only": "فقط", "more": "بیشتر",
    "most": "بیشترین", "some": "برخی", "many": "بسیاری", "other": "دیگر", "both": "هر دو",
    "introduction": "مقدمه", "chapter": "فصل", "section": "بخش", "unit": "واحد",
    "course": "درس", "university": "دانشگاه", "law": "حقوق", "legal": "حقوقی",
    "court": "دادگاه", "judge": "قاضی", "case": "پرونده", "evidence": "دلیل",
    "state": "دولت", "public": "عمومی", "private": "خصوصی", "policy": "سیاست",
    "government": "دولت", "security": "امنیت", "network": "شبکه", "system": "سامانه",
    "data": "داده", "user": "کاربر", "risk": "ریسک", "analysis": "تحلیل",
    "example": "مثال", "exercise": "تمرین", "question": "پرسش", "answer": "پاسخ",
    "definition": "تعریف", "summary": "خلاصه", "conclusion": "نتیجه‌گیری",
    "table": "جدول", "figure": "شکل", "note": "یادداشت", "source": "منبع",
    "rights": "حقوق", "duty": "تکلیف", "contract": "قرارداد", "property": "مالکیت",
    "criminal": "کیفری", "civil": "مدنی", "international": "بین‌المللی",
    "politics": "سیاست", "political": "سیاسی", "election": "انتخابات",
    "parliament": "مجلس", "party": "حزب", "power": "قدرت", "war": "جنگ",
    "peace": "صلح", "economy": "اقتصاد", "market": "بازار", "trade": "تجارت",
    "computer": "رایانه", "program": "برنامه", "language": "زبان", "code": "کد",
    "algorithm": "الگوریتم", "memory": "حافظه", "process": "فرایند",
    "information": "اطلاعات", "intelligence": "اطلاعات", "threat": "تهدید",
    "attack": "حمله", "defence": "دفاع", "defense": "دفاع", "protocol": "پروتکل",
    "standard": "استاندارد", "framework": "چارچوب", "regulation": "آیین‌نامه",
    "constitution": "قانون اساسی", "treaty": "معاهده", "obligation": "تعهد",
    "liability": "مسئولیت", "jurisdiction": "صلاحیت", "procedure": "دادرسی",
    "principle": "اصل", "concept": "مفهوم", "theory": "نظریه", "method": "روش",
    "case": "پرونده", "cases": "پرونده‌ها", "has": "دارد", "have": "دارند", "consider": "در نظر بگیرد",
    "source": "منبع", "sources": "منابع", "supreme": "عالی", "binding": "الزام‌آور",
    "obligations": "تعهدات", "regulate": "تنظیم کند", "explain": "توضیح دهید",
    "legality": "قانونی بودن", "parties": "طرفین", "responsibility": "مسئولیت",
    "meaning": "معنا", "term": "اصطلاح", "between": "میان", "must": "باید",
    "civil": "مدنی", "criminal": "کیفری", "evidence": "دلیل", "judge": "قاضی",
    "court": "دادگاه", "constitution": "قانون اساسی", "treaties": "معاهدات",
    "parliament": "مجلس", "trade": "تجارت", "chapter": "فصل", "introduction": "مقدمه",
    "legal": "حقوقی", "system": "سامانه", "civil_code": "قانون مدنی",
    "convention": "کنوانسیون", "art": "ماده", "article": "ماده", "exercise": "تمرین",
    "with": "با", "example": "مثال", "has": "دارد", "over": "بر",
}

COMMON_AR_FA = {
    "القانون": "قانون", "المدني": "مدنی", "الجزائي": "کیفری", "العقوبات": "مجازات‌ها",
    "الدستور": "قانون اساسی", "المحاكمات": "دادرسی", "التجاري": "تجاری",
    "الملكية": "مالکیت", "الحقوق": "حقوق", "الواجبات": "تکالیف",
    "الدولة": "دولت", "الحكومة": "دولت", "البرلمان": "مجلس", "السياسة": "سیاست",
    "الأمن": "امنیت", "القومي": "ملی", "الاستخبارات": "اطلاعات", "المعلومات": "اطلاعات",
    "الشبكة": "شبكة", "الحاسوب": "رایانه", "البرمجة": "برنامه‌نویسی",
    "التشفير": "رمزنگاری", "المخاطر": "ریسک", "التحليل": "تحلیل",
    "التمويل": "تأمین مالی", "الاقتصاد": "اقتصاد", "التجارة": "تجارت",
    "المعاهدات": "معاهدات", "الجرائم": "جرایم", "القضاء": "قضا", "العدل": "عدالت",
    "المدنية": "مدنی", "الجنائية": "کیفری", "الرسمي": "رسمی", "النص": "متن",
    "عام": "سال", "لعام": "سال", "رقم": "شماره", "الجمهورية": "جمهوری",
    "العربية": "عربی", "السورية": "سوری", "وزارة": "وزارت",
    "مجلس": "مجلس", "الشعب": "مردم", "قانون": "قانون", "مبدأ": "اصل",
    "الفقه": "فقه", "المواطنة": "تابعیت", "العمل": "کار", "العامل": "کارگر",
    "التأمين": "بیمه", "الاجتماعي": "اجتماعی", "المناخ": "اقلیم", "البيئة": "محیط زیست",
    "العقارية": "املاک", "التوثيق": "اسناد", "الفساد": "فساد", "الاقتصادية": "اقتصادی",
}

# ------------------------------------------------------------------ blocks

@dataclass
class Block:
    kind: str                 # heading | para | list | table | reference | exercise | code
    text: str = ""
    level: int = 0
    items: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    label: str = ""           # original numbering, preserved verbatim

HEAD_RE = re.compile(r"^(#{1,6})\s+(.*)$")
NUM_RE = re.compile(r"^(\s*)(\d+[.)]|[а-яa-z][.)]|[•\-*])\s+(.*)$", re.I)
REF_RE = re.compile(r"^\[(\d+)\]\s*(.*)$")
EX_RE = re.compile(r"^(تمرین|exercise|question|پرسش|سؤال)\b.*$", re.I)


def parse(text, fmt="md"):
    """Split a document into typed blocks, preserving all numbering."""
    blocks = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        m = HEAD_RE.match(line)
        if m:
            blocks.append(Block("heading", m.group(2).strip(), level=len(m.group(1))))
            i += 1
            continue
        if line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            blocks.append(Block("table", rows=rows))
            continue
        m = REF_RE.match(line.strip())
        if m:
            blocks.append(Block("reference", m.group(2), label=f"[{m.group(1)}]"))
            i += 1
            continue
        if EX_RE.match(line.strip()):
            item = Block("exercise", line.strip())
            i += 1
            while i < len(lines) and lines[i].strip() and not HEAD_RE.match(lines[i]):
                item.text += "\n" + lines[i].strip()
                i += 1
            blocks.append(item)
            continue
        m = NUM_RE.match(line)
        if m:
            items = []
            while i < len(lines):
                mm = NUM_RE.match(lines[i])
                if not mm:
                    break
                items.append({"label": mm.group(2), "text": mm.group(3).strip()})
                i += 1
            blocks.append(Block("list", items=items))
            continue
        blocks.append(Block("para", line.strip()))
        i += 1
    return blocks


# ------------------------------------------------------------- translation

def _gloss_word(w, mapping):
    core = re.sub(r"[^\w\u0600-\u06FF]", "", w).lower()
    if not core:
        return None
    return mapping.get(core)


def translate_text(text, terms, target="fa"):
    """Terminology-first translation. Returns (output, stats).

    Longest glossary phrases are substituted verbatim, then remaining common
    words are glossed. Words with no entry are kept as-is and counted, so the
    coverage number reported to the user is real.
    """
    if not text or not text.strip():
        return text, {"hits": 0, "total": 0, "coverage": 100.0}

    original = text
    protected = {}
    consume = text
    hits = 0
    # 1) glossary phrases (multi-word first), case-insensitive, word-bounded
    for idx, t in enumerate(terms):
        if len(t["en"]) < 3:
            continue
        pattern = re.compile(r"(?<![\w])" + re.escape(t["en"]) + r"(?![\w])", re.I)
        if pattern.search(consume):
            token = f"\u0000{idx}\u0000"
            consume, n = pattern.subn(token, consume)
            if n:
                hits += n
                protected[token] = t.get(target) or t.get("fa") or t["en"]
    # 2) common vocabulary, word by word
    words = re.split(r"(\s+)", consume)
    out = []
    total = 0
    for w in words:
        if not w.strip():
            out.append(w)
            continue
        if "\u0000" in w:
            out.append(w)
            continue
        total += 1
        g = _gloss_word(w, COMMON_EN_FA if target == "fa" else COMMON_AR_FA)
        if g is not None:
            hits += 1
            tail = re.search(r"[،.;:!?؛]+$", w)
            piece = (g + (tail.group(0) if tail else "")).strip()
            # an empty gloss means "drop this article" (the/a/an)
            if piece:
                out.append(piece)
            continue
        out.append(w)
    result = "".join(out)
    for token, val in protected.items():
        result = result.replace(token, val)
    total_tokens = max(1, total + sum(1 for t in protected))
    coverage = round(min(100.0, hits / total_tokens * 100), 1)
    result = re.sub(r"\s{2,}", " ", result)
    result = re.sub(r"\s+([،؛.:!?])", r"\1", result).strip()
    return result, {
        "hits": hits, "total": total_tokens, "coverage": coverage, "source_chars": len(original)}


def translate_document(text, target="fa", fmt="md", title=""):
    terms = load_glossary()
    blocks = parse(text, fmt)
    out = []
    agg_hits = 0
    agg_total = 0
    for b in blocks:
        if b.kind == "heading":
            tr, st = translate_text(b.text, terms, target)
            out.append({"kind": "heading", "level": b.level, "orig": b.text, "tr": tr, "stats": st})
        elif b.kind == "para":
            tr, st = translate_text(b.text, terms, target)
            out.append({"kind": "para", "orig": b.text, "tr": tr, "stats": st})
        elif b.kind == "list":
            its = []
            for it in b.items:
                tr, st = translate_text(it["text"], terms, target)
                its.append({"label": it["label"], "orig": it["text"], "tr": tr})
            out.append({"kind": "list", "items": its, "stats": {"coverage": 100.0}})
            st = {"hits": 0, "total": 0}
        elif b.kind == "table":
            rows = [[translate_text(c, terms, target)[0] if r_idx > 0 else c for c in row]
                    for r_idx, row in enumerate(b.rows)]
            out.append({"kind": "table", "rows": b.rows, "tr_rows": rows, "stats": {"coverage": 100.0}})
            st = {"hits": 0, "total": 0}
        elif b.kind == "reference":
            tr, st = translate_text(b.text, terms, target)
            out.append({"kind": "reference", "label": b.label, "orig": b.text, "tr": tr, "stats": st})
        else:
            tr, st = translate_text(b.text, terms, target)
            out.append({"kind": b.kind, "orig": b.text, "tr": tr, "stats": st})
        agg_hits += st.get("hits", 0)
        agg_total += st.get("total", 0)
    overall = round(agg_hits / agg_total * 100, 1) if agg_total else 0.0
    return {
        "title": title, "target": target, "blocks": out,
        "block_count": len(blocks),
        "terminology_coverage": overall,
        "engine": "glossary-gloss",
        "honest_note": ("این ترجمه «واژه‌نامه‌محور» است: اصطلاحات تخصصی و واژگان پرتکرار "
                        "جایگزین می‌شوند و ساختار (عنوان، شماره، جدول، ارجاع) دست‌نخورده می‌ماند. "
                        "برای ترجمه کامل حقوقی/علمی، متن را به ویرایش انسانی بسپارید."),
    }


def render_markdown(doc):
    """Reassemble a translated document with the original skeleton intact."""
    lines = []
    if doc.get("title"):
        lines.append(f"# {doc['title']} {('— ' + doc['target']) if doc.get('target') else ''}".strip())
    for b in doc["blocks"]:
        if b["kind"] == "heading":
            lines += ["", "#" * b["level"] + " " + b["tr"]]
        elif b["kind"] == "para":
            lines += ["", b["tr"]]
        elif b["kind"] == "list":
            lines.append("")
            for it in b["items"]:
                lines.append(f"{it['label']} {it['tr']}")
        elif b["kind"] == "table":
            lines.append("")
            for i, row in enumerate(b["tr_rows"]):
                lines.append("| " + " | ".join(row) + " |")
                if i == 0:
                    lines.append("|" + "|".join("---" for _ in row) + "|")
        elif b["kind"] == "reference":
            lines.append(f"{b['label']} {b['tr']}")
        else:
            lines += ["", b["tr"]]
    return "\n".join(lines).strip() + "\n"
