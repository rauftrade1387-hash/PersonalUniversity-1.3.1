"""Process-isolated AI runner.

Why a subprocess instead of an in-process ctypes binding?

  * llama.cpp's C API changes between releases; a wrong struct layout in ctypes
    corrupts memory and takes the whole app down with it (exactly the class of
    failure that produced the "engine did not start" bug).
  * A crash, a segfault or an out-of-memory inside model inference must never
    kill the student's study data or the HTTP server.
  * `llama-completion` is an official, maintained executable: we speak to it
    over stdin/stdout, so an upstream API change cannot break our process.

The runner is optional. If the binary or a model is missing, `generate()`
returns (None, None) and the app falls back to curriculum-based lessons,
labelled honestly.
"""
import json, os, re, shutil, subprocess, tempfile
from pathlib import Path

# A 3B model on a slow phone can take minutes: the prompt eval plus generation
# of ~300 tokens at ~3 tok/s is over 90s on its own. Generous, overridable.
TIMEOUT_DEFAULT = int(os.environ.get("PU_LLM_TIMEOUT", "300"))
last_error = [None]      # why the last generation failed, for the UI


def error():
    return last_error[0]


def _bin_dir():
    from engine import db
    return db.DATA / "bin"


_explicit_runner = [None]


def set_runner(path):
    """Called by the Android host after it extracts the bundled binary."""
    _explicit_runner[0] = path if path and Path(path).exists() else None
    return _explicit_runner[0]


def runner_path():
    """Locate the generator, preferring our own banner-free binary.

    `pu_gen` links libllama directly and prints ONLY the completion. The stock
    llama-cli writes a logo, model card and command list to stdout that leaks
    into answers, so it is only a last-resort fallback.
    """
    candidates = []
    if _explicit_runner[0]:
        candidates.append(Path(_explicit_runner[0]))
    candidates.append(_bin_dir() / "pu_gen")
    # On Android the binary ships as libpugen.so (so the installer extracts it
    # with exec permission); the Java host copies it out and reports the path.
    staged = os.environ.get("PU_PUGEN_PATH")
    if staged:
        candidates.insert(0, Path(staged))
    candidates += [_bin_dir() / "llama-completion", _bin_dir() / "llama-cli"]
    env = os.environ.get("PU_LLAMA_BIN")
    if env:
        candidates.insert(0, Path(env))
    for c in candidates:
        if c.exists() and os.access(c, os.X_OK):
            return c
    found = shutil.which("llama-completion") or shutil.which("llama-cli")
    return Path(found) if found else None


def model_path():
    from engine import llm
    return llm.active_model()


def available():
    return runner_path() is not None and model_path() is not None


def engine_present():
    """True when a generator binary exists (even with no model installed)."""
    return runner_path() is not None


def _fmt_chat(system, prompt):
    """Qwen/ChatML template — the same one llama.cpp applies for these models."""
    return (f"<|im_start|>system\n{system}<|im_end|>\n"
            f"<|im_start|>user\n{prompt}<|im_end|>\n"
            f"<|im_start|>assistant\n")


def generate(prompt, system, max_tokens=320, timeout=TIMEOUT_DEFAULT):
    """Run the model out-of-process. Returns (text, engine) or (None, None)."""
    exe = runner_path()
    model = model_path()
    if not exe or not model:
        return None, None
    threads = max(2, min(6, (os.cpu_count() or 4)))
    if exe.name.startswith("pu_gen"):
        # our own binary: prompt travels via file (no shell quoting pitfalls)
        pf = model.parent / ".prompt.txt"
        try:
            pf.write_text(_fmt_chat(system, prompt), encoding="utf-8")
        except OSError as e:
            last_error[0] = f"cannot write prompt: {e}"
            return None, None
        cmd = [str(exe), str(model), str(int(max_tokens)), str(threads), str(pf)]
    else:
        cmd = [str(exe), "-m", str(model), "-p", _fmt_chat(system, prompt),
               "-n", str(int(max_tokens)), "--temp", "0.4", "-t", str(threads),
               "--no-display-prompt", "--log-disable", "-st", "--simple-io"]
    try:
        # capture BYTES, not text: a model emitting multibyte UTF-8 can split a
        # character across pipe reads, and text=True then dies with
        # UnicodeDecodeError mid-generation (observed in testing).
        # The generator links libllama/libggml as shared objects. On Android they
        # live in nativeLibraryDir; on desktop next to the binary. Without this
        # the child dies with "cannot open shared object file".
        env = dict(os.environ)
        lib_dirs = [str(exe.parent), str(Path(exe).resolve().parent)]
        extra = os.environ.get("LD_LIBRARY_PATH")
        if extra:
            lib_dirs.append(extra)
        env["LD_LIBRARY_PATH"] = ":".join(dict.fromkeys(lib_dirs))
        r = subprocess.run(cmd, capture_output=True, env=env,
                           timeout=timeout, cwd=str(model.parent))
    except subprocess.TimeoutExpired:
        last_error[0] = "generation timed out"
        return None, None
    except OSError as e:
        last_error[0] = f"{type(e).__name__}: {e}"
        return None, None
    if r.returncode != 0:
        err = (r.stderr or b"").decode("utf-8", "replace") or f"exit {r.returncode}"
        last_error[0] = err.strip()[-300:]
        return None, None
    raw = (r.stdout or b"").decode("utf-8", "replace")

    # The CLI writes a banner, a loading spinner and a timing footer to stdout.
    # The ONLY reliable delimiters are the chat markers, so slice between them.
    if "<|im_start|>assistant" in raw:
        text = raw.split("<|im_start|>assistant", 1)[1]
    else:
        text = raw
    text = text.split("<|im_end|>", 1)[0]
    text = re.split(r"\n\s*\[\s*Prompt:", text)[0]
    # drop spinner frames and box-drawing art left over from the banner
    text = re.sub(r"[|\\/\-\b]{6,}", " ", text)
    text = re.sub(r"[\u2500-\u259F]+", "", text)
    text = re.sub(r"Loading model\.\.\.", "", text)
    text = re.sub(r"^\s*>\s*$", "", text, flags=re.M)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 8:
        last_error[0] = "model returned no usable text"
        return None, None
    return text, "llama-cpp"
