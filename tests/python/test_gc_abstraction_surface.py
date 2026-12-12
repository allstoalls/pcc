import os
from pathlib import Path
import subprocess
import textwrap

from pcc.frontends.python.codegen.runtime_abi import RUNTIME_SIGNATURES
from pcc.runtime.py.py_abi_constants import PY_TYPE_LIST


REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_HEADER = REPO_ROOT / "pcc" / "runtime" / "include" / "py_runtime.h"
PY_OBJ_PORT = REPO_ROOT / "pcc" / "runtime" / "py" / "py_obj.py"
LAYER1_CODEGEN = REPO_ROOT / "pcc" / "frontends" / "python" / "codegen" / "layer1.py"


BACKEND_REFCOUNT = 0
BACKEND_TRICOLOR = 1
BACKEND_CONCURRENT = 2
BACKEND_GENERATIONAL = 3
BACKEND_COLORED_RELOCATING = 4
BACKEND_INVALID = 9

# The relocation, collector-selection and stepping names went with GC1-GC4
# (item 2 (d)).
GC_SURFACE = [
    "pcc_gc_alloc",
    "pcc_gc_retain",
    "pcc_gc_release",
    "pcc_gc_load_ptr",
    "pcc_gc_store_ptr",
    "pcc_gc_store_root",
    "pcc_gc_frame_enter",
    "pcc_gc_frame_leave",
    "pcc_gc_safepoint",
    "pcc_gc_collect",
    "pcc_gc_pin",
    "pcc_gc_unpin",
    "pcc_gc_backend",
    "pcc_gc_telemetry",
]

GC_KIND_NAMES = [
    "PCC_GC_KIND_REFCOUNT_CYCLE",
    "PCC_GC_KIND_INCREMENTAL_TRICOLOR",
    "PCC_GC_KIND_CONCURRENT_MARK_SWEEP",
    "PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR",
    "PCC_GC_KIND_COLORED_RELOCATING",
]

GC_COUNTER_NAMES = [
    "PCC_GC_COUNTER_ALLOCATIONS",
    "PCC_GC_COUNTER_WRITE_BARRIERS",
    "PCC_GC_COUNTER_READ_BARRIERS",
    "PCC_GC_COUNTER_SAFEPOINTS",
    "PCC_GC_COUNTER_PIN_BALANCE",
    "PCC_GC_COUNTER_WORK_STEPS",
    "PCC_GC_COUNTER_DEBT_BYTES",
    "PCC_GC_COUNTER_MAX_PAUSE_US",
    "PCC_GC_COUNTER_MINOR_ALLOCATIONS",
    "PCC_GC_COUNTER_MINOR_COLLECTIONS",
    "PCC_GC_COUNTER_MINOR_BYTES",
    "PCC_GC_COUNTER_CMS_WORKER_STARTS",
    "PCC_GC_COUNTER_CMS_QUEUE_PUSHES",
    "PCC_GC_COUNTER_CMS_WORKER_DRAINS",
    "PCC_GC_COUNTER_CMS_MUTATOR_ASSISTS",
    "PCC_GC_COUNTER_RELOCATION_FORWARDS",
    "PCC_GC_COUNTER_RELOCATION_BARRIER_FORWARDS",
    "PCC_GC_COUNTER_RELOCATION_PIN_REJECTS",
    "PCC_GC_COUNTER_CMS_WORKER_TRACES",
    "PCC_GC_COUNTER_MINOR_ARENA_REFILLS",
    "PCC_GC_COUNTER_MINOR_ARENA_BUMPS",
    "PCC_GC_COUNTER_MINOR_ARENA_FALLBACKS",
    "PCC_GC_COUNTER_CMS_WORKER_STOPS",
    "PCC_GC_COUNTER_CMS_WB_FLUSHES",
]


def test_gc_abstraction_surface_is_public_runtime_abi():
    header = RUNTIME_HEADER.read_text(encoding="utf-8")
    for name in GC_SURFACE:
        assert name in header
        assert name in RUNTIME_SIGNATURES


def test_gc_backend_kinds_are_algorithmic_not_project_branded():
    header = RUNTIME_HEADER.read_text(encoding="utf-8")
    for name in GC_KIND_NAMES + GC_COUNTER_NAMES:
        assert name in header
    forbidden = [
        "PCC_GC_BACKEND_LUA",
        "PCC_GC_BACKEND_GO",
        "PCC_GC_BACKEND_OCAML",
        "PCC_GC_BACKEND_ZGC",
    ]
    for name in forbidden:
        assert name not in header


def test_pcc_python_collect_uses_gc_hook_not_direct_stub_return():
    py_obj = PY_OBJ_PORT.read_text(encoding="utf-8")
    assert 'extern("py_gc_collect"' in py_obj
    collect_body = py_obj.split('@c_abi_export("pcc_gc_collect")', 1)[1]
    collect_body = collect_body.split('@c_abi_export("pcc_gc_immortalize")', 1)[0]
    assert "py_gc_collect()" in collect_body


def test_refcount_entrypoints_are_compatibility_not_codegen_surface():
    header = RUNTIME_HEADER.read_text(encoding="utf-8")
    gc_pos = header.index("/* ---- GC interface")
    refcount_pos = header.index("/* ---- INCREF/DECREF compatibility")
    assert gc_pos < refcount_pos


def test_python_codegen_uses_gc_surface_for_owned_ref_release():
    layer1 = LAYER1_CODEGEN.read_text(encoding="utf-8")
    assert 'runtime["py_incref"]' not in layer1
    assert 'runtime["py_decref"]' not in layer1
