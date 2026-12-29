"""Moving-GC owners at generator, iterator and runtime callback boundaries.

IR checks do not qualify execution. Integration cases require the rebuilt
owned runtime and execute the same native program under all five collectors.
"""

import os
from pathlib import Path
import re
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python


SHAPES = '''
def values(xs: list):
    yield xs
    raise ValueError("generator exit")

def scan_dict(d: dict) -> int:
    total = 0
    try:
        for key, value in d.items():
            d = {}
            total += value
    except ValueError:
        return -1
    return total

class Cursor:
    def __init__(self):
        self.index = 0
    def __iter__(self) -> "Cursor":
        return self
    def __next__(self) -> int:
        if self.index == 3:
            raise StopIteration()
        self.index += 1
        return self.index

def scan_cursor() -> int:
    total = 0
    try:
        for value in Cursor():
            total += value
            if value == 2:
                raise ValueError("body exit")
    except ValueError:
        return total
    return -1
'''


def _owner_slot_released(body, owner):
    """The owner's root slot is cleared, directly or via an identity cast."""
    slots = set(re.findall(r"(%" + re.escape(owner) + r"[-\w.]*\.for\.obj\.addr[-\w.]*)", body))
    names = slots | {
        alias for alias, slot in re.findall(r"(%[-\w.]+) = bitcast ptr (%[-\w.]+) to ptr", body)
        if slot in slots
    }
    return any(
        re.search(r"@pcc_gc_store_root\(ptr " + re.escape(name) + r", ptr null\)", body)
        for name in names
    )


def _body(text, symbol):
    match = re.search(r"^define[^\n]*@" + re.escape(symbol) + r"\([^\n]*\) [^\n]*\{\n(.*?)^\}", text, re.M | re.S)
    assert match is not None, symbol
    return match[1]


@pytest.fixture
def shapes_ir(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "moving_owners.py"
    output = tmp_path / "moving_owners.ll"
    source.write_text(SHAPES)
    compile_python(str(source), str(output), emit_llvm_only=True,
                   python_library=True, backend="self",
                   ir_scaffold_mode="on")
    return output.read_text()


def test_generator_wrapper_roots_inputs_before_poll_and_reloads_them(shapes_ir):
    body = _body(shapes_ir, "user_moving_owners_values")
    assert body.index("@pcc_gc_frame_enter_lifo") < body.index("@pcc_thread_safepoint")
    assert "gen.arguments.borrowed" in body
    # The runtime reads the arguments from their rooted slots, after the poll,
    # and no argument is given to it by value.
    made = re.search(r"@py_gen_make\(ptr (%[-\w.]+), i64 \d+, ptr [^\n]*, i64 \d+\)", body)
    assert made is not None and body.index("@pcc_thread_safepoint") < made.start()
    assert "gen.arguments.borrowed" in made[1] or re.search(
        re.escape(made[1]) + r" = bitcast [^\n]*%gen\.arguments\.borrowed", body)
    assert body.count("@pcc_gc_frame_enter_lifo") == body.count("@pcc_gc_frame_leave_lifo")


def test_generator_resume_roots_both_owners_and_uses_root_derived_ssa(shapes_ir):
    body = _body(shapes_ir, "user_moving_owners_values__gen_resume")
    assert ".pcc.gc.frame.map.borrowed.2" in shapes_ir
    assert "gen.owner.borrowed.slots" in body
    assert body.index("@pcc_gc_frame_enter") < body.index("@pcc_thread_safepoint")
    assert re.search(r"%gen.borrowed.current[^\n]* = load ptr, ptr %gen.borrowed.slot", body)
    assert re.search(r"@py_gen_state\(ptr %gen.borrowed.current", body)
    assert "@py_gen_state(ptr %gen)" not in body


def test_dict_items_owns_source_independently_and_reloads_before_both_reads(shapes_ir):
    body = _body(shapes_ir, "user_moving_owners_scan_dict")
    assert "for.dict.items.source" in body
    assert body.count("for.dict.items.source.current") >= 4
    assert re.search(r"@py_dict_entry_key_at\(ptr %for.dict.items.source.current", body)
    assert re.search(r"@py_dict_entry_value_at\(ptr %for.dict.items.source.current", body)
    assert "for.dict.items.error" in body
    assert _owner_slot_released(body, "for.dict.items.source")


def test_custom_iterator_has_owned_root_reload_and_body_error_cleanup(shapes_ir):
    body = _body(shapes_ir, "user_moving_owners_scan_cursor")
    # What __iter__ returns has no proven class: the live iterator's own
    # __next__ answers, through the root that owns the iterator.
    step = re.search(r"@py_obj_private_for_next\(ptr (%for\.obj\.iter\.root[-\w.]*),", body)
    assert step is not None
    assert "@user_moving_owners_Cursor___next__(" not in body
    root = re.escape(step[1])
    assert re.search(r"@pcc_gc_frame_enter_local\w*\([^\n]*ptr " + root + r"\)", body)
    assert re.search(r"@pcc_gc_store_root\(ptr " + root + r", ptr null\)", body)
    # An exception in the loop body releases the iterator from the same root,
    # if the loop still owns it.
    release = re.search(
        r"@pcc_gc_clear_owned_root\(ptr " + root + r", i64 (%for\.obj\.iter\.owner[-\w.]*\.err\.release[-\w.]*)\)", body)
    assert release is not None, body
    assert re.search(re.escape(release[1]) + r" = zext i1 %[-\w.]+ to i64", body)


@pytest.mark.parametrize("module,symbol,callback", [
    ("py_dunder", "py_user_del_dispatch", "@user_py_dunder__call_user_unary_method_void"),
    ("py_exc_traceback", "user_py_exc_traceback__write_user_exception_heading", "@py_obj_str"),
    ("py_exc_traceback", "user_py_exc_traceback__tb_append_user_exc_heading", "@py_obj_str"),
])
def test_runtime_saved_exception_stays_owned_across_callback(tmp_path, monkeypatch, module, symbol, callback):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = Path(__file__).resolve().parents[2] / "pcc/runtime/py" / (module + ".py")
    output = tmp_path / (module + ".ll")
    compile_python(str(source), str(output), emit_llvm_only=True,
                   python_library=True, backend="self",
                   ir_scaffold_mode="on")
    body = _body(output.read_text(), symbol)
    # The callback runs with no pending exception. The saved one keeps a
    # reference of its own until the thread state owns it again; the collector
    # never moves it, so it needs no pin.
    saved = re.search(r"(%[\w.]+) = call ptr [^\n]*@py_current_exception\(\)", body)
    assert saved is not None, body
    retained = body.index("@py_incref", saved.end())
    cleared = body.index("@py_tls_exc_set", retained)
    call = body.index(callback, cleared)
    restored = body.index("@py_tls_exc_set", call)
    # Other references may end before that; the saved exception's own may not.
    slot = re.search(r"store ptr " + re.escape(saved[1]) + r", ptr (%[\w.]+)", body)[1]
    loads = "|".join(re.escape(name) for name in re.findall(r"(%[\w.]+) = load ptr, ptr " + re.escape(slot) + r"\n", body))
    releases = [match.start() for match in re.finditer(r"@py_decref\(ptr (?:" + loads + r")\)", body)]
    assert releases and min(releases) > restored
    assert "@pcc_gc_pin" not in body


NATIVE_PROGRAM = '''
import weakref
from pcc.extern import c_int64, extern
import gc
metric = extern("pcc_gc_telemetry", (c_int64,), c_int64)
events = []
keeper = []
watched = ValueError("keep")

def drive():
    index = 0
    while index < 8:
        gc.collect()
        index += 1

def values(value):
    drive()
    yield value
    drive()
    yield value

class Cursor:
    def __init__(self):
        self.index = 0
    def __iter__(self) -> "Cursor":
        if self.index == -1:
            raise ValueError("iterator entry")
        return self
    def __next__(self) -> int:
        if self.index == 3:
            raise StopIteration()
        self.index += 1
        return self.index
    def __del__(self):
        events.append(1)

class Victim:
    def __del__(self):
        drive()
        events.append(2)
        keeper.append(self)

def fail():
    victim = Victim()
    raise watched

def fail_unowned():
    # Only the unwinding holds this exception while the finalizer collects.
    victim = Victim()
    raise ValueError("unowned")

def scan():
    total = 0
    for value in Cursor():
        drive()
        total += value
    assert events == [1]
    for key, value in {"a": [1], "b": [2]}.items():
        drive()
        total += value[0]
    source = {"a": [3], "b": [4]}
    for key, value in source.items():
        source = {}
        drive()
        total += value[0]
    return total

def rejecting_cursor():
    cursor = Cursor()
    cursor.index = -1
    return cursor

def body_exit():
    drive()
    raise ValueError("body exit")

def return_from_loops():
    for outer in Cursor():
        for key, value in {"a": [19]}.items():
            for inner in Cursor():
                drive()
                return value[0]
    return -1

def exercise_loop_exits():
    before = len(events)
    try:
        for value in rejecting_cursor():
            assert False
    except ValueError:
        pass
    assert len(events) == before + 1
    try:
        for outer in Cursor():
            for key, value in {"a": [1]}.items():
                body_exit()
    except ValueError:
        pass
    assert len(events) == before + 2
    try:
        for key, value in {"a": [1]}.items():
            for inner in Cursor():
                drive()
                raise ValueError("explicit body exit")
    except ValueError:
        pass
    assert len(events) == before + 3
    for outer in Cursor():
        for inner in Cursor():
            drive()
            break
        break
    assert len(events) == before + 5
    assert return_from_loops() == 19
    assert len(events) == before + 7
    for value in Cursor():
        try:
            body_exit()
        except ValueError:
            continue
    assert len(events) == before + 8

def main():
    held = [17]
    alias = held
    identity = id(held)
    iterator = values(held)
    drive()
    assert next(iterator) is held
    drive()
    assert next(iterator) is alias
    assert id(held) == identity
    assert held == [17]
    assert scan() == 16
    try:
        fail()
    except ValueError as error:
        assert error is watched
        assert str(error) == "keep"
    assert events == [1, 2]
    try:
        fail_unowned()
    except ValueError as error:
        assert str(error) == "unowned"
    assert events == [1, 2, 2]
    assert len(keeper) == 2
    exercise_loop_exits()
    print("owners-ok")
main()
'''


@pytest.mark.parametrize("passes", ["default", "off"])
def test_moving_loop_exits_reach_owned_object_emitter(tmp_path, monkeypatch, passes):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline_targets import host_target_triple

    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", passes)
    source = tmp_path / "moving.py"
    output = tmp_path / "moving.ll"
    source.write_text(NATIVE_PROGRAM)
    compile_python(str(source), str(output), emit_llvm_only=True,
                   python_library=True, backend="self",
                   ir_scaffold_mode="on")
    ir_text = output.read_text()
    body = _body(ir_text, "user_moving_exercise_loop_exits")
    assert "for.obj.iter.owner" in body
    assert "@user_moving_body_exit" in body
    assert "for.dict.items.error" in body
    # Execute the precise root-state analysis and actual encoder, rather than
    # accepting an IR fixture whose exceptional joins have never been checked.
    data = emit_owned_object(ir_text, host_target_triple())
    assert len(data) > 0
    (tmp_path / "moving.o").write_bytes(data)


@pytest.mark.integration
def test_native_moving_generator_iterator_and_finalizer_owners(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "moving_owner_execution.py"
    binary = tmp_path / "moving_owner_execution"
    source.write_text(NATIVE_PROGRAM)
    python_program_compiler(str(source), str(binary), backend="self",
                            ir_scaffold_mode="on",
                            runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                         env=dict(os.environ))
    assert (run.returncode, run.stdout, run.stderr) == (0, "owners-ok\n", "")
