"""A program on macOS works without locks until it can have a second thread.

pcc/proof/darwin_threads.py has the argument and tests/proof/test_darwin_threads.py
the places in the source. Here programs run: the word in them, and threads that
start in the middle of something.
"""

import os
import platform
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen import process_threads
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift

REPO = Path(__file__).resolve().parents[2]
on_macos = pytest.mark.skipif(sys.platform != "darwin" or platform.machine() != "arm64", reason="for programs on macOS")


@pytest.mark.parametrize("source, raw", [
    ("import os\n", False),
    ("from .unsafe import x\n", False),
    ("from pcc import i64\n", False),
    ("from pcc.unsafe import load_i32\n", True),
    ("from pcc.extern import extern, c_int\n", True),
    ("from pcc import extern\n", True),
    ("import pcc.unsafe as u\n", True),
    ("import pcc\n", True),
    ("def f():\n    if f:\n        from pcc.unsafe import load_i32\n", True),
    ("class C:\n    def f(self):\n        try:\n            pass\n        except OSError:\n            import pcc.extern\n", True),
    ("def f(x):\n    match x:\n        case 1:\n            from pcc import unsafe\n", True),
    ("def f():\n    with f:\n        for x in f:\n            while x:\n                from pcc import unsafe\n", True),
])
def test_an_import_of_the_raw_modules_is_found_at_any_depth(source, raw):
    assert process_threads.imports_raw_access(parse_and_lift(source, "m.py", "m").body) is raw


def test_only_files_of_the_package_belong_to_it(tmp_path):
    inside = process_threads.__file__
    assert process_threads.belongs_to_pcc(inside)
    assert not process_threads.belongs_to_pcc(str(tmp_path / "pcc" / "unsafe.py"))
    assert not process_threads.belongs_to_pcc(__file__)
    assert not process_threads.belongs_to_pcc("")


@pytest.mark.parametrize("triple, says", [("arm64-apple-darwin25.0.0", True), ("x86_64-unknown-linux-gnu", False), ("x86_64-pc-windows-msvc", False)])
def test_main_says_that_it_is_alone_first(monkeypatch, triple, says):
    def calls(source):
        module = type_infer.infer_module(parse_and_lift(source, "m.py", "m"))
        text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
        main = text.split("define i32 @main(")[1].split("\n}")[0]
        return [line.split("@")[1].split("(")[0] for line in main.splitlines() if "call " in line and "@" in line]

    monkeypatch.setattr("pcc.frontends.python.pipeline_targets.host_target_triple", lambda: triple)
    plain = calls("print(1)\n")
    raw = calls("from pcc.unsafe import null\nprint(1)\n")
    assert plain.count("pcc_process_alone") == raw.count("pcc_process_alone") == int(says)
    assert "pcc_process_foreign" not in plain and raw.count("pcc_process_foreign") == int(says)
    if says:
        started = {"pcc_gc_register_precise_stackmap_table"} | {name for name in plain if "activation" in name or "frame" in name}
        assert set(plain[:plain.index("pcc_process_alone")]) <= started
        assert raw.index("pcc_process_alone") < raw.index("pcc_process_foreign") < raw.index("py_main_module_publish")


#: The one module of the test programs that reads the word. Otherwise it would take the word back itself.
READER = """
from pcc.unsafe import global_addr, load_i32


def word():
    return load_i32(global_addr("pcc_sole_thread"), 0)
"""

TRUST = """
import pcc.frontends.python.codegen.process_threads as threads

belongs = threads.belongs_to_pcc
threads.belongs_to_pcc = lambda path: path.endswith("seen_word.py") or belongs(path)
"""

PROGRAMS = {
    "threads": ("""
        import os
        import sys
        import threading
        from seen_word import word

        print("start", word())
        import json, socket, sqlite3, subprocess, zlib
        zlib.decompress(zlib.compress(b"text" * 100))
        sqlite3.connect(":memory:").execute("select 1").fetchall()
        print("own modules", word())
        child = os.fork()
        if child == 0:
            print("child", word())
            sys.stdout.flush()
            os._exit(0)
        os.waitpid(child, 0)
        print("parent", word())
        thread = threading.Thread(target=lambda: print("thread", word()))
        thread.start()
        thread.join()
        print("after", word())
        """, "start 1\nown modules 1\nchild 1\nparent 1\nthread -1\nafter -1\n"),
    "ctypes": ("""
        from seen_word import word

        print(word())
        import ctypes
        print(word())
        """, "1\n-1\n"),
    "raw module": ("""
        from seen_word import word

        def later():
            import uses_raw
            return uses_raw.answer()

        print(word())
        print(later(), word())
        """, "1\n7 -1\n"),
    "extension": ("""
        from seen_word import word

        print(word())
        import demo
        print(demo.add(3, 4), word())
        """, "1\n7 -1\n"),
}

EXTENSION = """
#define PY_SSIZE_T_CLEAN
#include <Python.h>
static PyObject *add(PyObject *self, PyObject *args) {
    long a = 0, b = 0;
    if (!PyArg_ParseTuple(args, "ll", &a, &b)) return NULL;
    return PyLong_FromLong(a + b);
}
static PyMethodDef methods[] = {{"add", add, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "demo", "", -1, methods};
PyMODINIT_FUNC PyInit_demo(void) { return PyModule_Create(&module); }
"""


@on_macos
@pytest.mark.integration
@pytest.mark.parametrize("name", PROGRAMS)
def test_the_word_follows_what_a_program_does(tmp_path, monkeypatch, pcc_runtime_archive, name):
    source, expected = PROGRAMS[name]
    (tmp_path / "seen_word.py").write_text(READER, encoding="utf-8")
    (tmp_path / "uses_raw.py").write_text(
        "from pcc.unsafe import load_i64, stack_alloc, store_i64\n\n\ndef answer():\n"
        "    place = stack_alloc(8)\n    store_i64(place, 0, 7)\n    return load_i64(place, 0)\n", encoding="utf-8")
    if name == "extension":
        from tests.python.test_pcc_native_extension_loader import _compile_extension

        monkeypatch.setenv("PCC_PACKAGE_SITE", str(_compile_extension(tmp_path, "demo", EXTENSION)))
    program, binary = tmp_path / "program.py", tmp_path / "program.out"
    program.write_text(textwrap.dedent(source), encoding="utf-8")
    # Only the compiler of this test takes the reader for one of its own modules, in its workers too.
    (tmp_path / "patched").mkdir()
    (tmp_path / "patched" / "sitecustomize.py").write_text(TRUST, encoding="utf-8")
    command = [
        sys.executable, "-c", "import sys; from pcc.frontends.python.pipeline import compile_python; compile_python("
        "sys.argv[1], sys.argv[2], backend='self', ir_scaffold_mode='on', runtime_archive=sys.argv[3])",
        str(program), str(binary), str(pcc_runtime_archive),
    ]
    paths = os.pathsep.join([str(tmp_path / "patched"), str(REPO)])
    built = subprocess.run(command, capture_output=True, text=True, timeout=300, env={**os.environ, "PYTHONPATH": paths})
    assert built.returncode == 0, built.stderr
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stdout, native.stderr) == (0, expected, "")


#: Each step starts a thread from code that runs in the middle of an operation which began without locks.
MIDDLE = """
import gc
import sys
import threading

shared, done = [], {}


def work(name):
    for index in range(300):
        shared.append((name, index))
        done[name] = done.get(name, 0) + 1
        if index % 50 == 0:
            gc.collect(0)


def start(name):
    thread = threading.Thread(target=work, args=(name,))
    thread.start()
    return thread


threads = []


class Dies:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        threads.append(start(self.name))


class Key:
    def __init__(self, value):
        self.value = value

    def __hash__(self):
        if FROM == "hash" and not threads:
            threads.append(start("hash"))
        return self.value % 3

    def __eq__(self, other):
        if FROM == "eq" and not threads:
            threads.append(start("eq"))
        return self.value == other.value

    def __lt__(self, other):
        if FROM == "sort" and not threads:
            threads.append(start("sort"))
        return self.value < other.value


def alone():
    items = [[index] for index in range(500)]
    table = {index: items[index] for index in range(500)}
    return sum([item[0] for item in items]) + len(table)


FROM = "nothing"
print(alone())
FROM = sys.argv[1]
if FROM == "lock":
    lock = threading.RLock()
    with lock:
        threads.append(start("lock"))
        with lock:
            print(alone())
elif FROM == "del":
    holder = [Dies("one"), Dies("two")]
    holder[0] = None
    holder.clear()
elif FROM == "cycle":
    ring = [Dies("ring")]
    ring.append(ring)
    del ring
    gc.collect()
elif FROM == "loop":
    seen = 0
    for item in [index for index in range(200)]:
        if item == 100:
            threads.append(start("loop"))
        seen += item
    print(seen, {name: start(name).name != "" for name in ("comp",)}, len([start(name) for name in ("list",)]))
else:
    keys = [Key(value) for value in (5, 3, 8, 1, 4, 5)]
    print([key.value for key in sorted(keys)])
    print(sorted(key.value for key in set(keys)), len({key: key.value for key in keys}))
    print(sorted(key.value for key in set(keys) & set(keys[:3])))
for thread in threading.enumerate():
    if thread is not threading.main_thread():
        thread.join()
print(sorted(done.items()), len(shared), len(set(shared)))
print(alone())
"""


@on_macos
@pytest.mark.integration
def test_a_thread_may_start_in_the_middle_of_anything(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    program, binary = tmp_path / "middle.py", tmp_path / "middle.out"
    program.write_text(MIDDLE, encoding="utf-8")
    compile_python(str(program), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=pcc_runtime_archive)
    for place in ("lock", "del", "cycle", "loop", "hash", "eq", "sort"):
        expected = subprocess.run([sys.executable, "-I", str(program), place], capture_output=True, text=True, timeout=60)
        assert (expected.returncode, expected.stderr) == (0, "")
        for settings in ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}):
            for _run in range(4):
                native = subprocess.run([str(binary), place], capture_output=True, text=True, timeout=60, env={**os.environ, **settings})
                assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, ""), (place, settings)
