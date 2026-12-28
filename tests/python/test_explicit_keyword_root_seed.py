"""Explicit keyword groups already own the private dictionary a call needs."""

import os
import re
import subprocess
import sys

import pytest

from tests.python.test_shared_call_binding import _emit, _function
from tests.owned_ir_validation import verify_ir_text


@pytest.mark.parametrize("arguments, merges", (
    ("second=2, first=1", 0),
    ("first=1, **extra", 1),
    ("first=1, **extra, last=3", 2),
    ("**extra", 1),
    ("**extra, last=3", 2),
))
def test_first_explicit_keyword_group_needs_no_empty_merge(arguments, merges):
    text = _emit("def target(**values):\n    return values\n"
                 "def probe(extra):\n    return target(" + arguments + ")\n")
    verify_ir_text(text)
    body = _function(text)
    calls = re.findall(r"\bcall\b[^\n]*@py_call_merge_kwargs_for_call\(", body)
    assert len(calls) == merges
    # Names known here go with the slots of their values, without a mapping.
    entry = "py_obj_call_slots" if merges else "py_obj_call_keywords_borrowed_roots"
    assert re.search(r"\bcall\b[^\n]*@" + entry + r"\(", body)


PROGRAM = '''import gc
events = []
dead = []
class Value:
    def __init__(self, name):
        self.name = name
    def __del__(self):
        dead.append(self.name)
def capture(**values):
    return values
def mark(name, value):
    events.append(name)
    gc.collect()
    return value
def call_explicit(fn, value):
    return fn(second=mark("second", value), first=mark("first", value))
class Mapping:
    def keys(self):
        events.append("keys")
        return ["middle"]
    def __getitem__(self, key):
        events.append("getitem:" + key)
        return 20
def mixed(fn):
    return fn(first=mark("first", 10), **Mapping(), last=mark("last", 30))
def duplicate(fn):
    return fn(first=mark("first", 1), **{"first": mark("duplicate", 2)}, last=mark("late", 3))
def duplicate_after_mapping(fn):
    return fn(**{"first": 1}, first=mark("duplicate", 2), last=mark("last", 3))
def fail():
    events.append("failure")
    raise LookupError("argument failed")
def failed_explicit(fn):
    return fn(first=Value("temporary"), second=fail())
def mapping_copy(fn, source):
    return fn(first=1, **source)
def positional_only(value, /):
    return value
def main():
    value = Value("held")
    result = call_explicit(capture, value)
    assert list(result) == ["second", "first"]
    assert result["first"] is value and result["second"] is value
    assert events == ["second", "first"]
    del value
    gc.collect()
    assert dead == []
    del result
    gc.collect()
    assert dead == ["held"]
    events.clear()
    result = mixed(capture)
    assert result == {"first": 10, "middle": 20, "last": 30}
    assert list(result) == ["first", "middle", "last"]
    assert events == ["first", "keys", "getitem:middle", "last"]
    events.clear()
    try:
        duplicate(capture)
    except TypeError:
        pass
    else:
        assert False
    assert events == ["first", "duplicate"]
    events.clear()
    try:
        duplicate_after_mapping(capture)
    except TypeError:
        pass
    else:
        assert False
    assert events == ["duplicate", "last"]
    events.clear()
    try:
        failed_explicit(capture)
    except LookupError as error:
        assert str(error) == "argument failed"
    else:
        assert False
    gc.collect()
    assert dead == ["held", "temporary"]
    assert events == ["failure"]
    source = {"second": 2}
    result = mapping_copy(capture, source)
    assert result == {"first": 1, "second": 2}
    assert source == {"second": 2}
    source["second"] = 9
    assert result["second"] == 2
    try:
        positional_only(value=1)
    except TypeError:
        pass
    else:
        assert False
    print("KEYWORD_ROOT_SEED_OK")
main()
'''


COPY_PROGRAM = """
events = []

class Argument:
    def __hash__(self):
        events.append("hash")
        return 45

def capture(**values):
    return values

def later():
    events.append("later")
    return 9

class Parent:
    def capture(self, first=0, **options):
        return first, options

class Child(Parent):
    def call(self, args, options):
        return super().capture(*args, **options)

def main():
    held = []
    source = {"drop": 0, "b": held, "a": held}
    del source["drop"]
    copied = capture(**source)
    print(copied is source, list(copied), copied["a"] is held, copied["b"] is held)
    copied["b"] = 3
    print(source["b"] is held)
    first, options = Child().call((4,), source)
    print(first, options is source, list(options), options["b"] is held)
    try:
        capture(**source, **{"a": 8})
    except TypeError:
        print("duplicate")
    invalid = {Argument(): held}
    events.clear()
    try:
        capture(**invalid, last=later())
    except TypeError as error:
        print(str(error), events)
    invalid.update({str(i): i for i in range(10)})
    events.clear()
    try:
        capture(**{}, **invalid, last=later())
    except TypeError as error:
        print(str(error), events)

main()
"""


def test_first_mapping_uses_an_independent_snapshot(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "first_dict.py"
    source.write_text(COPY_PROGRAM, encoding="utf-8")
    binary = source.with_suffix("")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, check=True, timeout=15)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    output = subprocess.run([str(binary)], capture_output=True, timeout=25)
    assert (output.returncode, output.stdout, output.stderr) == (0, expected.stdout, expected.stderr)


def test_keyword_seed_reference(tmp_path):
    source = tmp_path / "reference.py"
    source.write_text(PROGRAM)
    result = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "KEYWORD_ROOT_SEED_OK\n"


@pytest.mark.integration
def test_explicit_keyword_seed_native_all_gc(tmp_path, monkeypatch, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.delenv("PCC_PYTHON_IR_PASSES", raising=False)
    source = tmp_path / "keyword_seed.py"
    source.write_text(PROGRAM)
    binary = source.with_suffix("")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    for gc in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                                env=dict(os.environ, PCC_GC_BACKEND=str(gc), PATH="/nonexistent"))
        (tmp_path / ("gc" + str(gc) + ".stdout")).write_text(result.stdout)
        (tmp_path / ("gc" + str(gc) + ".stderr")).write_text(result.stderr)
        assert result.returncode == 0, (gc, result.stdout, result.stderr)
        assert result.stdout == "KEYWORD_ROOT_SEED_OK\n"


PARKING_PROGRAM = """import gc
import pcc.virtual_thread as vt
events = []
def pause(value):
    events.append("pause")
    vt.yield_now()
    gc.collect()
    return value
def capture(**values):
    return values
def worker():
    value = [7]
    result = capture(first=value, second=pause(value))
    assert result["first"] is value and result["second"] is value
    result["first"].append(9)
    assert result["second"] == [7, 9]
    gc.collect()
    assert events == ["pause"]
    return 1
def main():
    task = vt.spawn(worker)
    vt.run(1, 128)
    assert vt.result(task) == 1
    print("KEYWORD_PARKING_OK")
main()
"""


@pytest.mark.integration
def test_explicit_keyword_group_survives_parking_all_gc(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "keyword_parking.py"
    source.write_text(PARKING_PROGRAM)
    binary = source.with_suffix("")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    for gc in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                                env=dict(os.environ, PCC_GC_BACKEND=str(gc), PATH="/nonexistent"))
        (tmp_path / ("gc" + str(gc) + ".stdout")).write_text(result.stdout)
        (tmp_path / ("gc" + str(gc) + ".stderr")).write_text(result.stderr)
        assert result.returncode == 0, (gc, result.stdout, result.stderr)
        assert result.stdout == "KEYWORD_PARKING_OK\n"
