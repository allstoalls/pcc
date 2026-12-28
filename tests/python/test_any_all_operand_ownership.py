"""Runtime any/all walks own their source until every exit has finished."""

from itertools import product
import os
import subprocess

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.owned_runtime_model import Obj, Runtime
from tests.python.runtime_body_model import RUNTIME, load_functions


@pytest.mark.parametrize("want_all", (0, 1))
def test_plain_tuple_reads_stop_at_the_decisive_item(want_all):
    runtime = Runtime()
    ns = runtime.ns
    runtime.global_store("pcc_gc_config_initialized", 1)
    iterations = []
    reads = []

    def load(base, offset):
        reads.append(offset)
        return runtime.read(base, offset)

    # A fallback records its receiver and reports failure to create an
    # iterator. Every successful result must come from the real tuple walk.
    ns.update(load_ptr=load, untag_int=lambda word: word, py_obj_iter=iterations.append)
    load_functions(RUNTIME / "py_obj_ops_compare.py", {"py_builtin_any_all"}, ns)

    def check(values, tag=abi.PY_TYPE_TUPLE, fallback=False):
        size = abi.PYTUPLEOBJECT_ITEMS_OFFSET + len(values) * abi.C_POINTER_SIZE
        source = runtime.alloc(size)
        runtime.write(source, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, tag)
        runtime.write(source, abi.PYTUPLEOBJECT_LEN_OFFSET, len(values))
        for index, value in enumerate(values):
            item = runtime.true if value is True else runtime.false if value is False else value
            offset = abi.PYTUPLEOBJECT_ITEMS_OFFSET + index * abi.C_POINTER_SIZE
            runtime.write(source, offset, runtime.none if item is None else item)
        reads.clear()
        iterations.clear()
        result = ns["py_builtin_any_all"](source, want_all)
        if fallback:
            assert iterations == [source] and result == -1
        else:
            assert not iterations
            assert result == int((all if want_all else any)(values))

    for values in product((False, True, None, 0, -(1 << 62), (1 << 62) - 1), repeat=3):
        check(values)
    check(())
    check((want_all,) * 512)
    check((want_all,) * 513, fallback=True)
    check((1 - want_all, Obj("unknown")))
    assert reads == [abi.PYTUPLEOBJECT_ITEMS_OFFSET]
    check((want_all, Obj("unknown")), fallback=True)
    for tag in (abi.PY_TYPE_LIST, abi.PY_TYPE_INSTANCE):
        check((1 - want_all,), tag, fallback=True)
        assert not reads
    for flag in ("pcc_gc_refcount_provenance_probe", "pcc_debug_runtime_enabled_cache",
                 "pcc_diagnostics_runtime_log_fast_state"):
        runtime.global_store(flag, 1)
        check((1 - want_all,), fallback=True)
        runtime.global_store(flag, 0)
    runtime.global_store("pcc_gc_config_initialized", 0)
    check((1 - want_all,), fallback=True)


def _run(source, tmp_path, compiler, runtime):
    path = tmp_path / "any_all_owner.py"
    path.write_text(source)
    binary = tmp_path / "any_all_owner"
    compiler(str(path), str(binary), backend="self",
             runtime_archive=str(runtime))
    for backend in (0,):
        result = subprocess.run(
            [str(binary)], capture_output=True, text=True, timeout=20,
            env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
        )
        assert result.returncode == 0, (backend, result.stdout, result.stderr)
        yield backend, result.stdout


TUPLE_PROTOCOL = '''import gc

events = []
error = ValueError("truth")

class Probe:
    def __bool__(self):
        global source
        events.append("truth")
        source = None
        gc.collect()
        raise error

class Different(tuple):
    def __iter__(self):
        events.append("iter")
        return iter((False, True))

class Append:
    def __bool__(self):
        changing.append(True)
        return False

assert any((None, -1, Probe())) is True
assert all((True, 0, Probe())) is False
assert events == []
source = (None, 0, Probe(), True)
try:
    any(source)
except ValueError as caught:
    assert caught is error and source is None
else:
    raise AssertionError("truth exception lost")
assert events == ["truth"]
assert any(Different((False,))) is True
assert all(Different((True,))) is False
assert events == ["truth", "iter", "iter"]
changing = [Append()]
assert any(changing) is True and len(changing) == 2
assert all((True, 1, None)) is False and any(()) is False and all(()) is True
print("ANY_ALL_TUPLE_OK")
'''


def test_tuple_truth_protocol_reference(capsys):
    exec(TUPLE_PROTOCOL, {})
    assert capsys.readouterr() == ("ANY_ALL_TUPLE_OK\n", "")


def test_tuple_truth_protocol_native(tmp_path, pcc_runtime_archive, python_program_compiler):
    for backend, output in _run(TUPLE_PROTOCOL, tmp_path, python_program_compiler, pcc_runtime_archive):
        assert output == "ANY_ALL_TUPLE_OK\n", (backend, output)


@pytest.mark.parametrize("builtin", ["any", "all"])
def test_any_all_release_temporary_and_preserve_borrowed_sources(
    tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch, builtin,
):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = '''import gc
from pcc.extern import extern, c_int64
heap = extern("pcc_os_heap_in_use_bytes", (), c_int64)
def dictionary(value) -> dict:
    return {value: 42}
def scan(count, empty, values):
    for repeat in range(count):
        assert BUILTIN(value > 0 for value in empty) == EMPTY
        assert BUILTIN(value > 0 for value in values) == NONEMPTY
        assert not BUILTIN(list([0, 0]))
        assert BUILTIN(tuple([1, 1]))
        assert not BUILTIN(dictionary(0))
        assert BUILTIN(dictionary(1))
        assert BUILTIN(values) == NONEMPTY
        assert values == [0, 1]
def main():
    empty = []
    values = [0, 1]
    scan(2000, empty, values)
    gc.collect()
    before = heap()
    scan(2000, empty, values)
    gc.collect()
    print(heap() - before)
main()
'''.replace("BUILTIN", builtin).replace("NONEMPTY", str(builtin == "any")).replace(
        "EMPTY", str(builtin == "all"))
    for backend, output in _run(source, tmp_path, python_program_compiler, pcc_runtime_archive):
        if backend == 0:
            assert int(output) < 16384, output


@pytest.mark.parametrize("builtin", ["any", "all"])
def test_any_all_release_sources_on_error_and_callback_rebinding(
    tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch, builtin,
):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = '''import gc
destroyed = 0
anchor = None
class Bomb:
    def __bool__(self):
        raise ValueError("truth")
class Items:
    def __init__(self, mode):
        self.mode = mode
        self.done = False
    def __iter__(self):
        return self
    def __next__(self):
        if self.mode == 1:
            raise ValueError("item")
        if self.done:
            raise StopIteration
        self.done = True
        if self.mode == 2:
            return Bomb()
        return True
class Source:
    def __init__(self, mode: int):
        self.mode = mode
    def __del__(self):
        global destroyed
        destroyed += 1
    def __iter__(self):
        global anchor
        if self.mode == 0:
            raise ValueError("iter")
        if self.mode == 4:
            return 5
        if self.mode == 3:
            anchor = None
            gc.collect()
        return Items(self.mode)
def make(mode) -> object:
    return Source(mode)
def main():
    global anchor
    caught = 0
    for repeat in range(32):
        for mode in range(3):
            try:
                BUILTIN(make(mode))
            except ValueError:
                caught += 1
        try:
            BUILTIN(make(4))
        except TypeError:
            caught += 1
        anchor = make(3)
        assert BUILTIN(anchor)
    gc.collect()
    print(caught, destroyed)
main()
'''.replace("BUILTIN", builtin)
    for backend, output in _run(source, tmp_path, python_program_compiler, pcc_runtime_archive):
        assert output == "128 160\n", (backend, output)
