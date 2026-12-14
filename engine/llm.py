"""On-device language model bridge (offline AI).

Three tiers, always reported honestly to the UI so no user is told they are
talking to a model when they are not:

  tier 1  llama.cpp    — a real GGUF model (e.g. Qwen2.5-1.5B-Instruct Q4_K_M)
                         loaded from the app's private storage. This is what
                         runs on a phone: llama.cpp is the only mature way to
                         run a transformer locally on ARM without a server.
  tier 2  Ollama       — a desktop-only convenience: if one is listening on
                         127.0.0.1:11434 we use it (bigger models, faster).
  tier 3  curriculum   — deterministic, high-quality lesson construction from
                         the installed syllabus. No model involved; labelled
                         as such in every response.

Nothing here downloads anything at runtime: a user picks a GGUF file they own
and the app copies it into its private storage.
"""
import json, os, shutil
from pathlib import Path

MODEL_DIR_NAME = "models"
DEFAULT_PROMPT = "تو استادی دلسوز، دقیق و فارسی‌زبان در دانشگاه شخصی هستی."

# Small (0.5B–1.5B) models ignore abstract instructions and copy the style of
# whatever examples they see. These two short exemplars anchor the answer to the
# requested structure and stop the model drifting into unrelated domains — the
# failure mode observed in testing. Keep them short: they cost prompt tokens.
# One exemplar only, written as an ANSWER (no label the model could continue).
FEW_SHOT = (
    "تعهد قراردادی الزامی است که از توافق دو طرف پدید می‌آید و هر طرف را به انجام کاری مکلف می‌کند؛ "
    "مثلاً خریدار به پرداخت ثمن و فروشنده به تحویل مبیع متعهد است.\n\n"
)

# Recommended quantisations, smallest first. Sizes are the real file sizes.
CATALOG = [
    {"id": "qwen2.5-0.5b-instruct-q4_k_m", "label": "Qwen2.5 0.5B (سبک — سریع روی گوشی)",
     "approx_mb": 400, "ram_mb": 700, "quality": "پایه", "recommended": False},
    {"id": "qwen2.5-1.5b-instruct-q4_k_m", "label": "Qwen2.5 1.5B (پیشنهادی — تعادل کیفیت و سرعت)",
     "approx_mb": 1000, "ram_mb": 1600, "quality": "خوب", "recommended": True},
    {"id": "qwen2.5-3b-instruct-q4_k_m", "label": "Qwen2.5 3B (کیفیت بالا — گوشی قدرتمند)",
     "approx_mb": 1900, "ram_mb": 3000, "quality": "بالا", "recommended": False},
]


def _state():
    from engine import db
    return db.DATA


def model_dir():
    d = _state() / MODEL_DIR_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def _llama_import():
    try:
        from llama_cpp import Llama  # noqa: F401
        return Llama
    except Exception:
        return None


def installed_models():
    out = []
    for f in sorted(model_dir().glob("*.gguf")):
        out.append({"file": f.name, "mb": round(f.stat().st_size / 1e6, 1)})
    return out


def active_model():
    """The .gguf file the app is using, or None."""
    m = os.environ.get("PU_MODEL")
    if m and (model_dir() / m).exists():
        return model_dir() / m
    files = sorted(model_dir().glob("*.gguf"))
    return files[0] if files else None


def install_model(src_path):
    """Copy a user-supplied GGUF into private storage; validate the magic bytes."""
    src = Path(src_path)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    with open(src, "rb") as fh:
        magic = fh.read(4)
    if magic != b"GGUF":
        raise ValueError("فایل انتخاب‌شده یک مدل GGUF معتبر نیست")
    dst = model_dir() / src.name
    if dst.exists():
        dst.unlink()
    shutil.copyfile(src, dst)
    return {"file": dst.name, "mb": round(dst.stat().st_size / 1e6, 1)}


def status():
    from engine import llama_runner
    llama = _llama_import() is not None
    runner = llama_runner.engine_present()
    model = active_model()
    return {
        "llama_cpp": llama,
        "runner": runner,
        "runner_path": str(llama_runner.runner_path()) if llama_runner.runner_path() else None,
        "ready": bool(model and (runner or llama)),
        "error": llama_runner.error(),
        "model": model.name if model else None,
        "model_mb": round(model.stat().st_size / 1e6, 1) if model else None,
        "installed": installed_models(),
        "catalog": CATALOG,
        "tier": "llama" if (model and (runner or llama)) else "curriculum",
        "device": "android" if os.environ.get("ANDROID_PRIVATE") else "desktop",
    }


_llm = None
_llm_name = None


def _load():
    global _llm, _llm_name
    Llama = _llama_import()
    model = active_model()
    if not Llama or not model:
        return None
    if _llm is not None and _llm_name == model.name:
        return _llm
    # conservative thread count: phones get hot and throttle quickly
    threads = max(2, min(6, (os.cpu_count() or 4) - 1))
    _llm = Llama(model_path=str(model), n_ctx=2048, n_threads=threads, verbose=False)
    _llm_name = model.name
    return _llm


def _clean_answer(text, prompt):
    """Remove artefacts small models leak into the answer.

    Observed in testing: the model echoes the question, the "پرسش:/پاسخ:" labels
    and even the exemplar. Students must never see the scaffolding.
    """
    import re
    t = text.strip()
    # an echoed question line
    t = re.sub(r"^\s*پرسش\s*[:：].*?\n", "", t)
    t = re.sub(r"^\s*پاسخ(\s*\([^)]*\))?\s*[:：]\s*", "", t)
    # the model repeating the prompt verbatim at the start
    p = prompt.strip()
    if p and t.startswith(p):
        t = t[len(p):].lstrip(" :：-\n")
    # ...or echoing it right after the answer's opening clause ("تعریف قرارداد چیست: ...")
    # General case: the model opens with the question's head word-for-word
    # ("تعریف قرارداد در حقوق مدنی یک اتفاقی..."). Compare the first N words of
    # the question with the start of the answer and drop the repeated part.
    qwords = [w for w in re.split(r"\s+", p) if w]
    awords = t.split()
    same = 0
    for qw, aw in zip(qwords, awords):
        if qw.strip("؟?.،:") == aw.strip("؟?.،:"):
            same += 1
        else:
            break
    if same >= 3:
        rest = " ".join(awords[same:]).lstrip("؟?:، ")
        if len(rest.split()) >= 4:
            t = rest
    t = re.sub(r"^\s*(چیست|یعنی چه|چیست\?)\s*[:：]?\s*", "", t)
    # leaked exemplar sentence
    t = t.replace("تعهد قراردادی الزامی است که از توافق دو طرف پدید می‌آید و هر طرف را به انجام کاری مکلف می‌کند؛", "")
    return t.strip() or text.strip()


def generate(prompt, system=DEFAULT_PROMPT, max_tokens=380):
    """Returns (text, source). source is 'llama-cpp', 'llama' or None.

    Order matters: the out-of-process runner is tried first because a crash in
    inference must never take down the web server or the student's data.
    """
    from engine import llama_runner
    if llama_runner.available():
        # Qwen's ChatML already provides the user/assistant turn structure, so the
        # exemplar just sits at the head of the user message.
        grounded = "پرسش: " + prompt + "\n\n" + FEW_SHOT + "پاسخ:"
        text, eng = llama_runner.generate(grounded, system, max_tokens=max_tokens)
        if text:
            return _clean_answer(text, prompt), eng

    # optional in-process path (llama-cpp-python) for desktop installs
    llm = _load()
    if llm is None:
        return None, None
    out = llm.create_chat_completion(
        messages=[{"role": "system", "content": system},
                  {"role": "user", "content": prompt}],
        max_tokens=max_tokens, temperature=0.4,
    )
    return out["choices"][0]["message"]["content"].strip(), "llama"
