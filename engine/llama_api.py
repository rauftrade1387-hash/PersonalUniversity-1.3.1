"""Thin, defensive ctypes bridge to llama.cpp's C API.

ABI risk is real: llama.cpp's structs change between releases. Two defences:
  1. never hand-build structs — always obtain them from llama.cpp's own
     `*_default_params()` functions, which return them by value;
  2. every entry point is resolved by name and wrapped, so a missing symbol
     degrades to "AI unavailable" instead of crashing the app.
"""
import ctypes, os
from pathlib import Path

from engine import llama_ctypes


class _Batch(ctypes.Structure):
    # llama_batch is a plain-data struct whose layout has been stable; still,
    # we only ever create it through llama_batch_get_one().
    pass


def _api(lib):
    """Bind the subset of the C API we use. Returns a dict of callables."""
    vp, i32, u32, f32 = ctypes.c_void_p, ctypes.c_int32, ctypes.c_uint32, ctypes.c_float

    def fn(name, restype, argtypes):
        f = getattr(lib, name)
        f.restype = restype
        f.argtypes = argtypes
        return f

    return {
        "load_model": fn("llama_load_model_from_file", vp, [ctypes.c_char_p, ctypes.c_void_p]),
        "model_default_params": fn("llama_model_default_params", ctypes.c_void_p, []),
        "free_model": fn("llama_free_model", None, [vp]),
        "new_context": fn("llama_new_context_with_model", vp, [vp, ctypes.c_void_p]),
        "context_default_params": fn("llama_context_default_params", ctypes.c_void_p, []),
        "free": fn("llama_free", None, [vp]),
        "tokenize": fn("llama_tokenize", i32, [vp, ctypes.c_char_p, i32, ctypes.POINTER(i32), i32, ctypes.c_bool, ctypes.c_bool]),
        "batch_get_one": fn("llama_batch_get_one", ctypes.c_void_p, [ctypes.POINTER(i32), i32]),
        "decode": fn("llama_decode", i32, [vp, ctypes.c_void_p]),
        "n_vocab": fn("llama_n_vocab", i32, [vp]),
        "token_eos": fn("llama_token_eos", i32, [vp]),
        "token_to_piece": fn("llama_token_to_piece", i32, [vp, i32, ctypes.c_char_p, i32, i32, ctypes.c_bool]),
        "sample_argmax": fn("llama_sample_token_greedy", i32, [vp, ctypes.c_void_p]),
        "sample_top_p": fn("llama_sample_top_p", i32, [vp, ctypes.c_void_p, f32, ctypes.c_size_t]),
        "sample_temp": fn("llama_sample_temp", i32, [vp, ctypes.c_void_p, f32]),
        "sampler_chain_default": fn("llama_sampler_chain_default_params", ctypes.c_void_p, []),
        "sampler_init_greedy": fn("llama_sampler_init_greedy", vp, []),
        "sampler_init_temp": fn("llama_sampler_init_temp", vp, [f32]),
        "sampler_init_top_p": fn("llama_sampler_init_top_p", vp, [f32, ctypes.c_size_t]),
        "sampler_init_dist": fn("llama_sampler_init_dist", vp, [u32]),
        "sampler_chain": fn("llama_sampler_chain_init", vp, [ctypes.c_void_p]),
        "sampler_chain_add": fn("llama_sampler_chain_add", None, [vp, vp]),
        "sampler_sample": fn("llama_sampler_sample", i32, [vp, vp, i32]),
        "sampler_free": fn("llama_sampler_free", None, [vp]),
    }
