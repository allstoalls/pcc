"""Module-global reads resolve the namespace and the key once per read site.

Python Language Reference, section 4.2.2 (Resolution of names): a free name
in a function body is looked up in the module's global namespace at each
execution, then in builtins.  Section 7.12 (The global statement) lets a
function rebind or delete that binding.  The read-site cell caches the
namespace, pinned key and a checked entry number. Each execution reads the
current binding, so rebinding, a type change, ``del`` (NameError), a late
definition through ``globals()``, the builtins fallback and a rebinding done
by the providing module stay visible.

The host check reads the emitted IR.  The integration check compiles the
two-module program with pcc, runs it and compares its output with CPython.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

from tests.python.test_owned_import_binding_roots import body, emit


PROVIDER = '''LIMIT = 10


class Arena:
    def __init__(self, n):
        self.n = n


def scale(x):
    return x * LIMIT


def set_limit(v):
    global LIMIT
    LIMIT = v
'''

ENTRY = '''import site_provider
from site_provider import Arena, scale

COUNTER = 1


def read_counter():
    return COUNTER


def is_arena(x):
    return type(x) is Arena


def read_late():
    return LATE


def uses_len(xs):
    return len(xs)


def main():
    total = 0
    for i in range(1000):
        total += read_counter()
    print("counter", total)
    global COUNTER
    COUNTER = 5
    print("rebound", read_counter())
    COUNTER = "text"
    print("rebound-type", read_counter())
    del COUNTER
    try:
        read_counter()
    except NameError as exc:
        print("deleted", type(exc).__name__)
    try:
        read_late()
    except NameError:
        print("late missing")
    globals()["LATE"] = 42
    print("late", read_late())
    COUNTER = 9
    print("restored", read_counter())
    print("arena", is_arena(Arena(1)), is_arena(3))
    print("scale", scale(3))
    site_provider.set_limit(7)
    print("scale after provider rebind", scale(3), site_provider.LIMIT)
    print("module attr", site_provider.LIMIT + 1)
    print("builtin", uses_len([1, 2, 3]))
    hits = 0
    for i in range(2000):
        if is_arena(Arena(i)):
            hits += 1
    print("hits", hits)


main()
'''

EXPECTED = '''counter 1000
rebound 5
rebound-type text
deleted NameError
late missing
late 42
restored 9
arena True False
scale 30
scale after provider rebind 21 7
module attr 8
builtin 3
hits 2000
'''


def test_global_read_uses_site_cell(tmp_path, monkeypatch):
    # A name with no module-level definition is resolved dynamically at
    # each read; ``globals()`` can bind it later.
    text = emit(tmp_path, monkeypatch, "def read():\n    return LATE\n")
    read = body(text, "user_consumer_read")
    call = re.search(
        r"call [^\n]*@py_module_attr_get_site_indexed\(ptr (@[^,\s]+), ptr [^,]+, ptr [^)]+\)", read,
    )
    assert call, read
    assert not re.search(r"call [^\n]*@py_module_attr_get\(", read)
    assert "@py_module_attr_get_site(" not in read
    # Only the indexed entry point receives space for a third word.
    cell = re.escape(call.group(1))
    assert re.search(r"^" + cell + r" = internal global \[3 x i64\] zeroinitializer", text, re.M), call.group(1)


@pytest.mark.integration
def test_legacy_and_indexed_site_storage(tmp_path, pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime

    source = tmp_path / "site.c"
    source.write_text(r'''
#include "py_runtime.h"
extern int32_t pcc_sole_thread, pcc_one_runs;

int main(void) {
    /* This control uses a fresh process and creates no threads. */
    pcc_sole_thread = pcc_one_runs = 1;
    int64_t old[3] = {0, 0, 123456};
    PccModuleAttrSite indexed = {0, 0, 0};
    if (sizeof(indexed) != 3 * sizeof(int64_t)) return 1;
    PyObject *value = py_list_new(0);
    if (!value || py_module_attr_set("probe", "item", value) != 0) return 2;
    for (int i = 0; i < 3; i++) {
        PyObject *a = py_module_attr_get_site(old, "probe", "item");
        PyObject *b = py_module_attr_get_site_indexed(&indexed, "probe", "item");
        if (a != value || b != value) return 3;
        py_decref(a);
        py_decref(b);
    }
    if (old[2] != 123456) return 4;
    if (!old[0] || !old[1] || old[0] != indexed.attrs || old[1] != indexed.key) return 5;
    if (indexed.place <= 0) return 6;
    if (py_module_attr_del("probe", "item") != 0) return 7;
    if (py_module_attr_get_site(old, "probe", "item")) return 8;
    if (py_module_attr_get_site_indexed(&indexed, "probe", "item")) return 9;
    py_decref(value);
    return old[2] == 123456 ? 0 : 10;
}
''', encoding="utf-8")
    binary = tmp_path / "site"
    compile_owned_c_with_runtime(source, binary, runtime_archive=Path(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                         env={"PATH": "/nonexistent"})
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")


def test_site_cache_reference(tmp_path):
    (tmp_path / "site_provider.py").write_text(PROVIDER, encoding="utf-8")
    entry = tmp_path / "site_entry.py"
    entry.write_text(ENTRY, encoding="utf-8")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [sys.executable, str(entry)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=20,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_site_cache_native_matches_cpython(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi
    from pcc.tools.runtime_archive_provenance import manifest_is_stale_for_current_codegen

    manifest = json.loads(Path(str(pcc_runtime_archive) + ".provenance.json").read_text())
    assert not manifest_is_stale_for_current_codegen(manifest), "runtime/codegen identity mismatch"
    for name, value in {
        "PCC_PY_FRONTEND_JOBS": "1",
        "PCC_SELF_BACKEND_JOBS": "1",
        "PCC_NO_AUTO_PCC1": "1",
        "PCC_SELF_LINK": "pcc",
        "PCC_SELF_BACKEND_OBJECT_CACHE": "0",
        "PCC_PY_FRONTEND_IR_CACHE": "0",
        "PCC_RUNTIME_ARCHIVE": str(pcc_runtime_archive),
    }.items():
        monkeypatch.setenv(name, value)
    provider = tmp_path / "site_provider.py"
    entry = tmp_path / "site_entry.py"
    provider.write_text(PROVIDER, encoding="utf-8")
    entry.write_text(ENTRY, encoding="utf-8")
    binary = tmp_path / "site-cache"
    compile_python_multi(
        [str(provider), str(entry)], str(binary),
        module_names=["site_provider", "site_entry"], entry_module="site_entry",
        backend="self", ir_scaffold_mode="on",
        runtime_archive=str(pcc_runtime_archive),
    )
    environment = dict(os.environ, PATH="/nonexistent")
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=30,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
