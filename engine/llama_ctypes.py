"""ctypes binding for llama.cpp (Android/desktop) — no PyPI dependency.

Why ctypes instead of llama-cpp-python: there is no Android wheel, and building
that package's C extension for Chaquopy needs its own toolchain. llama.cpp
exposes a stable C API (`llama.h`), so calling it directly from ctypes costs a
few hundred lines instead of a second cross-compilation project.

The binding is intentionally small: load model, tokenize, evaluate, sample.
That is everything a study assistant needs, and every call degrades to
`None` (never an exception into the UI) when the library or model is absent.
"""
import ctypes, ctypes.util, os, sys
from pathlib import Path

_lib = None
_lib_error = None

LLAMA_DEFAULT_SEED = 0xFFFFFFFF


class _Params(ctypes.Structure):
    """Opaque-enough mirror of llama_context_params; only sizes matter for us.

    Rather than mirroring the evolving struct field by field (it changes between
    releases and a wrong size corrupts memory), we ask llama.cpp for its own
    default params via llama_context_default_params(), which returns by value.
    """


def _candidate_dirs():
    dirs = []
    env = os.environ.get("PU_LLAMA_DIR")
    if env:
        dirs.append(Path(env))
    here = Path(__file__).resolve().parent
    dirs.append(here.parent / "libs")            # bundled next to the payload
    dirs.append(here)                            # same dir as the module
    if os.name != "nt":
        for p in ("/usr/local/lib", "/usr/lib", "/usr/lib/x86_64-linux-gnu"):
            dirs.append(Path(p))
    return dirs


def lib():
    """Load libllama once. Returns None when unavailable (never raises)."""
    global _lib, _lib_error
    if _lib is not None:
        return _lib
    if _lib_error is not None:
        return None
    names = ["libllama.so", "libllama.dylib", "llama.dll", "libllama.so.0"]
    for d in _candidate_dirs():
        for n in names:
            p = d / n
            if p.exists():
                try:
                    # libggml* must be resolvable first
                    for dep in ("libggml.so", "libggml-base.so", "libggml-cpu.so"):
                        dp = d / dep
                        if dp.exists():
                            try:
                                ctypes.CDLL(str(dp), mode=ctypes.RTLD_GLOBAL)
                            except OSError:
                                pass
                    _lib = ctypes.CDLL(str(p), mode=ctypes.RTLD_GLOBAL)
                    return _lib
                except OSError as e:
                    _lib_error = str(e)
    if _lib_error is None:
        found = ctypes.util.find_library("llama")
        if found:
            try:
                _lib = ctypes.CDLL(found)
                return _lib
            except OSError as e:
                _lib_error = str(e)
        else:
            _lib_error = "libllama not found"
    return None


def available():
    return lib() is not None


def error():
    return _lib_error
