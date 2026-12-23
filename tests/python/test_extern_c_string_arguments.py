"""Managed string arguments cross the raw C ABI with bounded pin leases."""
from __future__ import annotations

import re

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from tests.owned_ir_validation import verify_ir_text
from tests.python.root_copy_ir import root_copy_calls
from tests.python.root_slot_contract import RootSlotContract


# A lease call, lease status label or lease cleanup helper, not ``release``.
_LEASE = re.compile(r"[._]leases?[._]")

HEADER = '''from pcc.extern import extern, c_str, c_ptr, c_rawptr, c_obj, c_int64, c_abi_export
pair = extern("c_string_pair_probe", (c_str, c_str, c_int64), c_int64)
identity = extern("c_string_identity_probe", (c_str, c_obj), c_obj)
'''


def _compile(tmp_path, body, directive=""):
    source = tmp_path / "string_args.py"
    output = tmp_path / "string_args.ll"
    source.write_text(directive + HEADER + body)
    compile_python(str(source), str(output), emit_llvm_only=True,
                   python_library=True, backend="self",
                   ir_scaffold_mode="on")
    text = output.read_text()
    verify_ir_text(text)
    return text


def _body(text, name):
    match = re.search(r"^define[^\n]*@user_string_args_" + name + r"\([^\n]*\)[^\n]*\{\n(.*?)^\}", text, re.M | re.S)
    assert match, name
    return match[1]


def _probe_roots(text):
    module = parse_self_backend_module(text)
    function = next(fn for fn in module.functions if fn.name == "user_string_args_probe")
    blocks = get_indexed_function_kernel(function).materialize_legacy_blocks(function)
    return RootSlotContract(blocks, module.globals_)


def _paths_to_consumer(roots, producer_block, offset, is_consumer):
    """Every CFG path reaching this producer's exact successful handoff."""
    by_name = {block.name: block for block in roots.blocks}
    successors = {}
    for block in roots.blocks:
        term = block.terminator
        if term.kind == "br":
            successors[block.name] = term.data[:1]
        elif term.kind == "br_cond":
            successors[block.name] = term.data[1:]
        else:
            assert term.kind in ("ret", "ret_void", "unreachable"), term.kind
            successors[block.name] = ()
    reaching = {block.name for block in roots.blocks
                if any(is_consumer(ins) for ins in block.instructions)}
    assert reaching, "published result has no consumer"
    while True:
        previous = set(reaching)
        reaching.update(name for name, targets in successors.items()
                        if name != producer_block.name and any(target in reaching for target in targets))
        if previous == reaching:
            break
    pending = [(producer_block, offset, [], frozenset())]
    paths = []
    while pending:
        block, start, path, visited = pending.pop()
        assert block.name not in visited, "handoff must not cross another producer iteration"
        visited = visited | {block.name}
        for ins in block.instructions[start:]:
            path.append(ins)
            if is_consumer(ins):
                paths.append(path)
                break
        else:
            targets = [name for name in successors[block.name]
                       if name in reaching and name != producer_block.name]
            assert targets, "producer does not reach its successful handoff"
            pending.extend((by_name[name], 0, list(path), visited) for name in targets)
    assert paths
    return paths


def _assert_independent_extern_result(text, symbol, argument_count):
    roots = _probe_roots(text)
    slot, called, args = roots.slot, roots.called, roots.args
    invocations = [(block, index, ins) for block, index, ins in roots.rows if called(ins, symbol)]
    assert len(invocations) == 1
    block, index, invoke = invocations[0]
    published = block.instructions[index + 1]
    assert published.kind == "store" and published.data[1] == invoke.data[0], (
        "foreign result needs an immediate first store before any parking cleanup"
    )
    output = slot(published.data[3])
    output_frame = roots.require_owning(output, allow_lifo=True)[:2]
    # One collector (22d737106): the object never moves, so the call takes
    # no address lease; an owning root keeps each operand alive instead.
    assert not any(ins.kind == "call" and _LEASE.search(ins.data[2]) for _, _, ins in roots.rows)

    # The foreign arguments, followed only through a fresh managed-root read
    # and the optional UTF-8 projection, not through arbitrary SSA names.
    origins = {}
    for _, _, ins in roots.rows:
        source = roots.root_read(ins)
        if source is not None:
            origins[ins.data[0]] = slot(source)
    for _, _, ins in roots.rows:
        if called(ins, "py_str_utf8"):
            origins[ins.data[0]] = origins[args(ins)[0]]
    operands = [origins[value] for value in args(invoke) if value in origins]
    assert len(operands) == argument_count
    assert len(set(operands + [output])) == argument_count + 1
    for operand in operands:
        roots.require_owning(operand)

    def consumes(ins):
        return called(ins, "pcc_gc_take_slot") and slot(args(ins)[0]) == output

    for path in _paths_to_consumer(roots, block, index + 2, consumes):
        retired = False
        for ins in path:
            if ins.kind == "store":
                assert slot(ins.data[3]) != output, "result overwritten before handoff"
            if called(ins, "pcc_gc_store_root"):
                assert slot(args(ins)[0]) != output, "result cleared before handoff"
            if called(ins, "pcc_gc_frame_leave") or called(ins, "pcc_gc_frame_leave_lifo"):
                if slot(args(ins)[0]) == output_frame:
                    assert not retired
                    retired = True
                    continue
            if retired and ins.kind == "call":
                assert consumes(ins), "result registration retired before the final take"
        takes = [ins for ins in path if called(ins, "pcc_gc_take_slot")]
        assert [slot(args(ins)[0]) for ins in takes] == list(reversed(operands)) + [output]
        reloads = [position for position, ins in enumerate(path) if ins.kind == "load"
                   and ins.data[0].startswith("extern.result.current") and slot(ins.data[3]) == output]
        assert len(reloads) == 1 and reloads[0] > max(path.index(ins) for ins in takes[:-1])
    # No stale raw return pointer may be reused after cleanup; consumers must
    # reload/take the independent output slot even when the object aliases an input.
    body = _body(text, "probe")
    assert len(re.findall(r"%" + re.escape(invoke.data[0]) + r"(?![\w.$])", body)) == 2
    roots.assert_frame_exits()


def test_c_string_projection_follows_all_argument_evaluation(tmp_path):
    text = _compile(tmp_path, '''
def probe(left: str, make, collect) -> int:
    return pair(left, make(), collect())
''')
    body = _body(text, "probe")
    foreign = body.index("@c_string_pair_probe(")
    callback_calls = list(re.finditer(r"@py_obj_call_value_roots\(([^)]*)\)", body))
    callbacks = [match.start() for match in callback_calls]
    projections = [m.start() for m in re.finditer("@py_str_utf8\\(", body)]
    assert len(projections) == 2
    assert len(callbacks) == 2 and max(callbacks) < min(projections) < foreign
    roots = _probe_roots(text)
    for name, callback in zip(("make", "collect"), callback_calls):
        slots = re.findall(r"ptr (%[\w.$]+)", callback[1])
        # A call without arguments passes its callable and its output only.
        assert ", ptr null, i64 0, " in callback[1]
        assert len(slots) == 2 and len({roots.slot(value[1:]) for value in slots}) == 2
        for value in slots:
            roots.require_owning(value[1:], allow_lifo=True)
        copies = [copy for copy in root_copy_calls(body) if copy.destination == slots[0]]
        assert len(copies) == 1 and copies[0].source.startswith("%" + name + ".addr.")
    assert "extern.argument.cleanup" in body
    # One collector: no prior pin is read before the take (item 2 (d)).
    assert "extern.pin.prior" not in body
    assert "@pcc_gc_take_slot(" in body
    assert "@pcc_gc_store_root(" in body[:min(callbacks)]


def test_c_string_dynamic_value_is_checked_before_layout_access(tmp_path):
    text = _compile(tmp_path, '''
def probe(value, other: str) -> int:
    return pair(value, other, 0)
''')
    body = _body(text, "probe")
    assert body.index("@py_obj_type_tag(") < body.index("@py_str_utf8(")
    assert "extern.string.invalid" in body
    assert "extern.string.valid" in body
    assert "c_str argument must be str" in text or "\\63\\5F\\73\\74\\72" in text


def test_c_string_managed_result_survives_alias_cleanup(tmp_path):
    text = _compile(tmp_path, '''
def probe(value: str):
    return identity(value, value)
''')
    _assert_independent_extern_result(text, "c_string_identity_probe", 2)


@pytest.mark.parametrize("mutation", ["missing-publication", "late-publication", "aliased-output", "early-clear"])
def test_extern_result_contract_rejects_unprotected_handoffs(tmp_path, mutation):
    text = _compile(tmp_path, '''
def probe(value: str):
    return identity(value, value)
''')
    _assert_independent_extern_result(text, "c_string_identity_probe", 2)
    publication = re.search(
        r"^  (%[\w.$]+) = call ptr [^\n]*@c_string_identity_probe\([^\n]*\)\n"
        r"(  store ptr \1, ptr (%[\w.$]+)\n)", text, re.M,
    )
    assert publication
    stored = publication[2]
    if mutation == "missing-publication":
        replacement = ""
    elif mutation == "late-publication":
        replacement = "  call void () @pcc_gc_safepoint()\n" + stored
    elif mutation == "aliased-output":
        argument = re.search(r"@pcc_gc_store_root\(ptr (%extern\.argument[^,]+),", text)
        assert argument
        replacement = stored.replace(publication[3], argument[1])
    else:
        replacement = stored + "  store ptr null, ptr " + publication[3] + "\n"
    damaged = text.replace(stored, replacement, 1)
    with pytest.raises(AssertionError):
        _assert_independent_extern_result(damaged, "c_string_identity_probe", 2)


@pytest.mark.parametrize("directive", ["__pcc_freestanding__", "__pcc_runtime_port__"])
def test_c_string_pointer_lane_remains_raw(tmp_path, directive):
    text = _compile(tmp_path, '''
from pcc import i64
@c_abi_export("c_string_pair_probe")
def raw_pair(left, right, value: i64) -> i64:
    return value
@c_abi_export("user_string_args_probe")
def probe(left, right) -> i64:
    return pair(left, right, 0)
'''.replace('def probe(left, right) -> i64:',
               'def probe(left, right) -> i64:' if directive == '__pcc_freestanding__'
               else 'def probe(left, right) -> int:'), directive + " = True\n")
    body = _body(text, "probe")
    assert "@py_str_utf8(" not in body
    assert "extern.string.invalid" not in body


@pytest.mark.parametrize("value", ['b"bytes"', '17', 'None', '[1]', '1.5'])
def test_c_string_non_string_values_keep_runtime_validation(tmp_path, value):
    text = _compile(tmp_path, '''
def probe() -> int:
    return pair(''' + value + ''', "other", 0)
''')
    body = _body(text, "probe")
    assert "extern.string.invalid" in body
    assert body.index("@py_obj_type_tag(") < body.index("@py_str_utf8(")


def test_c_string_later_exception_releases_prior_operands(tmp_path):
    text = _compile(tmp_path, '''
def fail() -> int:
    raise ValueError("later operand")
def probe(value: str) -> int:
    try:
        return pair(value, value, fail())
    except ValueError:
        return 7
''')
    body = _body(text, "probe")
    assert "extern.argument.cleanup" in body
    assert body.index("@user_string_args_fail(") < body.index("@py_str_utf8(")
    cleanups = re.findall(r"(?ms)^extern.argument.cleanup[^:]*:\n(.*?)(?=^[\w.]+:|\Z)", body)
    assert any(part.count("@pcc_gc_take_slot(") == 2 for part in cleanups)


_NATIVE_SOURCE = '''from pcc import i64
from pcc.extern import extern, c_str, c_ptr, c_obj, c_int, c_int64, c_void, c_abi_export
length = extern("strlen", (c_str,), c_int64)
pair = extern("test_cstr_pair", (c_str, c_str, c_int64), c_int64)
callback_read = extern("test_cstr_callback_read", (c_str, c_obj, c_ptr), c_int64)
identity = extern("test_cstr_identity", (c_str, c_obj), c_obj)
object_callback = extern("test_obj_callback_identity", (c_obj, c_ptr), c_obj)
object_error = extern("test_obj_callback_error", (c_obj, c_ptr), c_obj)
state = extern("test_cstr_pin_state", (c_ptr,), c_int64)
pin = extern("pcc_gc_pin", (c_ptr,), c_void)
unpin = extern("pcc_gc_unpin", (c_ptr,), c_void)
collect = extern("pcc_gc_collect", (c_int,), c_int64)

def later() -> int:
    collect(0)
    return 3

def failing() -> int:
    collect(0)
    raise ValueError("later argument")

@c_abi_export("test_cstr_callback")
def callback(value) -> i64:
    values = [value]
    collect(0)
    return 0

@c_abi_export("test_cstr_error_callback")
def error_callback(value) -> i64:
    raise ValueError("foreign")

def invalid(value):
    try:
        length(value)
    except TypeError:
        print("type")

def check():
    left = "ab" + str(123)
    right = "é" + str(456)
    print(length(left))
    print(pair(left, right, later()))
    print(pair("q" + str(8), "r" + str(9), later()))
    print(callback_read(left, left, callback))
    tracked = [1, 2]
    returned = object_callback(tracked, callback)
    print(returned is tracked)
    try:
        object_error(tracked, error_callback)
    except ValueError as error:
        print(error)
    # One collector: pins are inert, so compare with the flag the pin left.
    pin(left)
    pinned = state(left)
    print(pair(left, left, later()))
    print(state(left) == pinned)
    result = identity(left, left)
    print(result == left)
    print(state(left) == pinned)
    try:
        pair(left, right, failing())
    except ValueError:
        print("later")
    print(state(left) == pinned)
    unpin(left)
    before = state(left)
    result = identity(left, left)
    print(result == left)
    print(state(left) == before)
    invalid(b"bytes")
    invalid(17)
    invalid(None)
    invalid([1])
    invalid(1.5)
    print(length("done"))
check()
'''

_NATIVE_CALLEES = '''
declare i64 @strlen(ptr)
declare void @py_incref(ptr)
define ptr @test_obj_callback_error(ptr %owner, ptr %callback) {
entry:
  %ignore = call i64 %callback(ptr %owner)
  ; The callback left ValueError pending. Return a valid owned alias anyway
  ; so the caller must preserve that exception through result/root cleanup.
  call void @py_incref(ptr %owner)
  ret ptr %owner
}
define ptr @test_obj_callback_identity(ptr %owner, ptr %callback) {
entry:
  ; The callback collects. One collector: the caller's root, not a pin,
  ; keeps the owner alive, so the caller gets the same object back.
  %ignore = call i64 %callback(ptr %owner)
  call void @py_incref(ptr %owner)
  ret ptr %owner
}
define i64 @test_cstr_pair(ptr %a, ptr %b, i64 %c) {
entry:
  %la = call i64 @strlen(ptr %a)
  %lb = call i64 @strlen(ptr %b)
  %sum = add i64 %la, %lb
  %out = add i64 %sum, %c
  ret i64 %out
}
define i64 @test_cstr_callback_read(ptr %text, ptr %owner, ptr %callback) {
entry:
  %before = call i64 @strlen(ptr %text)
  %ignore = call i64 %callback(ptr %owner)
  %after = call i64 @strlen(ptr %text)
  %same = icmp eq i64 %before, %after
  %result = zext i1 %same to i64
  ret i64 %result
}
define ptr @test_cstr_identity(ptr %text, ptr %owner) {
entry:
  call void @py_incref(ptr %owner)
  ret ptr %owner
}
define i64 @test_cstr_pin_state(ptr %owner) {
entry:
  %p = getelementptr i8, ptr %owner, i64 12
  %flags = load i32, ptr %p
  %pin = and i32 %flags, 64
  %result = zext i32 %pin to i64
  ret i64 %result
}
'''


def test_c_string_native_regression_shape_compiles_to_verified_ir(tmp_path):
    source = tmp_path / "string_native.py"
    output = tmp_path / "string_native.ll"
    source.write_text(_NATIVE_SOURCE)
    compile_python(str(source), str(output), emit_llvm_only=True,
                   backend="self", ir_scaffold_mode="on")
    text = output.read_text()
    verify_ir_text(text)
    assert "@test_cstr_callback_read(" in text
    assert "@pcc_gc_take_slot(" in text


@pytest.mark.integration
def test_c_string_arguments_execute_all_collectors(tmp_path, pcc_runtime_archive):
    import os
    import subprocess
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline_targets import host_target_triple

    source = tmp_path / "string_native.py"
    output = tmp_path / "string_native"
    callee = tmp_path / "string_callees.o"
    source.write_text(_NATIVE_SOURCE)
    target = host_target_triple()
    callee.write_bytes(emit_owned_object('target triple = "' + target + '"\n' + _NATIVE_CALLEES, target))
    compile_python(str(source), str(output), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive),
                   object_inputs=(str(callee),))
    expected = "5\n13\n7\n1\nTrue\nforeign\n13\nTrue\nTrue\nTrue\nlater\nTrue\nTrue\nTrue\n" + "type\n" * 5 + "4\n"
    for gc in (0,):
        result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30,
            env=dict(os.environ, PCC_GC_BACKEND=str(gc), PCC_GC_MINOR_ALLOC_MAX="4096", PATH="", PCC_HOST_PYTHON="/nonexistent/host-python"))
        (tmp_path / ("gc" + str(gc) + ".stdout")).write_text(result.stdout)
        (tmp_path / ("gc" + str(gc) + ".stderr")).write_text(result.stderr)
        assert result.returncode == 0, (gc, result.returncode, result.stdout, result.stderr)
        assert result.stderr == "", (gc, result.stderr)
        assert result.stdout == expected, (gc, result.stdout)


class _PinModel:
    """Run actual extern release methods against a root and pin-flag model.

    One collector (item 2 (d)): code generation emits no pin or unpin, and
    the fused runtime's take drops its unpin, so the model has neither; a
    call to either fails with AttributeError.
    """
    def __init__(self):
        from pcc.frontends.python.codegen.extern_lowering import ExternScaffoldMixin
        self._extern_load_root = ExternScaffoldMixin._extern_load_root.__get__(self)
        self._extern_take_root = ExternScaffoldMixin._extern_take_root.__get__(self)
        self._extern_release_roots = ExternScaffoldMixin._extern_release_roots.__get__(self)
        self.current_func_def = None
        self.runtime = {name: name for name in (
            "pcc_gc_load_ptr", "pcc_gc_take_slot",
            "pcc_py_gc_minor_graph_lock", "pcc_py_gc_minor_graph_unlock")}
        self.builder = self
        self.slots = {}
        self.events = []

    def _fresh(self, name):
        return name

    def _as_gc_ptr(self, slot):
        return slot

    def _emit_gc_frame_leave_lifo_for_slot(self, slot):
        self.events.append(("leave", slot))

    def _gc_release(self, value, known_object):
        assert value["refs"] > 0, "double release"
        value["refs"] -= 1
        self.events.append(("release", value["name"]))

    def call(self, function, args, name=None):
        if function == "pcc_gc_load_ptr":
            return self.slots[args[1]]
        if function == "pcc_gc_take_slot":
            # One collector: transfer the owner; no pin state to restore.
            slot, = args
            value = self.slots[slot]
            self.slots[slot] = None
            self.events.append(("take", slot))
            return value
        raise AssertionError("unexpected runtime call " + function)

    def acquire(self, slot, value, owned=False):
        value["refs"] += 1  # pcc_gc_store_root retains its own reference
        self.slots[slot] = value
        return (slot, owned)


@pytest.mark.parametrize("initial_pin", [False, True])
def test_extern_root_cleanup_leaves_alias_pin_flag_alone(initial_pin):
    model = _PinModel()
    obj = {"name": "object", "pinned": initial_pin, "refs": 2}
    first = model.acquire("first", obj)
    second = model.acquire("second", obj, owned=True)
    model._extern_release_roots((first, second))
    # One collector: cleanup neither reads nor restores a pin (item 2 (d)).
    assert obj["pinned"] is initial_pin
    assert obj["refs"] == 1  # caller's borrowed owner survives; temporary is consumed
    assert model.slots == {"first": None, "second": None}
    assert [item for item in model.events if item[0] == "take"] == [("take", "second"), ("take", "first")]
    assert ("release", "object") in model.events


def test_extern_root_cleanup_uses_relocated_slot_value():
    model = _PinModel()
    old = {"name": "old", "pinned": False, "refs": 1}
    root = model.acquire("value", old, owned=True)
    moved = {"name": "moved", "pinned": False, "refs": old["refs"]}
    model.slots["value"] = moved
    model._extern_release_roots((root,))
    assert ("release", "moved") in model.events
    assert ("release", "old") not in model.events
    assert moved["pinned"] is False
    assert moved["refs"] == 0


def test_c_string_thread_roots_transfer_without_duplicate_frame_leave(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    text = _compile(tmp_path, '''
def probe(value: str, later) -> int:
    return pair(value, value, later())
''')
    body = _body(text, "probe")
    assert "extern.argument.root" in body
    assert re.search(r"@pcc_gc_frame_enter(?:_local)?(?:_mapped)?\(", body)
    assert "@pcc_gc_take_slot(" in body
    # One collector: no prior pin is read (item 2 (d)).
    assert "extern.pin.prior" not in body


def test_c_string_native_callees_emit_owned_object():
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline_targets import host_target_triple
    target = host_target_triple()
    text = 'target triple = "' + target + '"\n' + _NATIVE_CALLEES
    verify_ir_text(text)
    assert len(emit_owned_object(text, target)) > 0


@pytest.mark.parametrize("value", ['"hello"', '1.5'])
def test_extern_typed_constants_read_no_pin_header(tmp_path, value):
    body = _body(_compile(tmp_path, '''
def probe() -> int:
    return pair(''' + value + ''', "other", 0)
'''), "probe")
    # One collector: no extern argument reads its header's pin bit, for a
    # static str literal or a heap float (item 2 (d)).
    assert not re.search(r"(?m)^extern\.pin\.header", body)
    assert not re.search(r"\bcall\b[^\n]*@pcc_gc_pin\(", body)


@pytest.mark.parametrize("owned", [False, True])
def test_extern_operand_releases_root_reference_and_only_owned_source(owned):
    model = _PinModel()
    obj = {"name": "source", "pinned": False, "refs": 1}
    root = model.acquire("argument", obj, owned)
    assert obj["refs"] == 2
    model._extern_release_roots((root,))
    assert obj["refs"] == (0 if owned else 1)


@pytest.mark.parametrize("alias", [False, True])
def test_extern_managed_result_transfers_exactly_one_reference(alias):
    model = _PinModel()
    argument = {"name": "argument", "pinned": False, "refs": 1}
    argument_root = model.acquire("argument", argument)
    result = argument if alias else {"name": "result", "pinned": False, "refs": 0}
    result["refs"] += 1  # Foreign c_obj return is an owned reference.
    result_root = model.acquire("result", result, owned=True)
    if alias:
        result_root = (result_root[0], True)
    model._extern_release_roots((argument_root,))
    transferred = model._extern_take_root(result_root)
    assert transferred is result
    assert result["refs"] == (2 if alias else 1)
    assert argument["refs"] == (2 if alias else 1)
    assert result["pinned"] is False
    model._gc_release(transferred, known_object=True)
    assert result["refs"] == (1 if alias else 0)


def test_callback_alias_shape_roots_value_before_collection(tmp_path):
    """Keep the independent review's callback reproducer in the native gate.

    The callback stores its borrowed argument in a rooted list and collects.
    One collector (4b2cc8f04): code generation emits no pin or unpin, so the
    list's root, entered before the collection, keeps the value reachable.
    """
    source = tmp_path / "callback_alias.py"
    output = tmp_path / "callback_alias.ll"
    source.write_text(_NATIVE_SOURCE)
    compile_python(str(source), str(output), emit_llvm_only=True,
                   backend="self", ir_scaffold_mode="on")
    text = output.read_text()
    verify_ir_text(text)
    match = re.search(r"^define[^\n]*@test_cstr_callback\([^\n]*\)[^\n]*\{\n(.*?)^\}", text, re.M | re.S)
    assert match
    body = match[1]
    assert not re.search(r"@pcc_gc_(?:un)?pin\(", body)
    collect = body.index("@pcc_gc_collect(")
    assert body.index("@py_list_append(ptr %list.new") < collect
    assert re.search(r"@pcc_gc_frame_enter(?:_local)?(?:_mapped)?\([^\n]*, ptr %values\.addr", body[:collect])
    stored = re.search(r"store ptr %values\.owned\.resolve[^\n]*, ptr %values\.addr", body)
    assert stored and stored.start() < collect


def test_c_string_projection_call_and_partial_failure_take_no_lease(tmp_path):
    body = _body(_compile(tmp_path, '''
def probe(left: str, right: str) -> int:
    return pair(left, right, 0)
'''), "probe")
    foreign = body.index("@c_string_pair_probe(")
    projections = [match.start() for match in re.finditer(r"@py_str_utf8\(", body)]
    assert len(projections) == 2 and max(projections) < foreign
    # One collector (22d737106): no lease call, lease status branch or lease
    # cleanup. A failure after the first operand still releases it.
    assert not _LEASE.search(body)
    assert "extern.argument.cleanup" in body
    assert "@pcc_gc_take_slot(" in body[foreign:]


def test_foreign_lease_helpers_match_native_host_method_signatures():
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_METHODS
    from pcc.frontends.python.codegen._l1_codegen_static_methods import L1_CODEGEN_STATIC_METHODS
    from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports
    expected={
        "_extern_release_foreign_leases":("self","leases"),
        "_extern_check_lease_cleanup":("self","failed","roots"),
        "_extern_cleanup_block":("self","roots","target","leases"),
        "_extern_raise_pending":("self","error_block","owned_result"),
    }
    static={item['name']:item for item in L1_CODEGEN_STATIC_METHODS}
    exports=_default_native_module_exports('pcc.frontends.python.codegen.layer1')
    methods=exports['pcc.frontends.python.codegen.layer1']['L1CodeGen']['methods']
    native={item['name']:item for item in methods}
    assert len(static) == len(L1_CODEGEN_STATIC_METHODS) == len(L1_CODEGEN_HOST_METHODS)
    assert tuple(item['name'] for item in L1_CODEGEN_STATIC_METHODS) == L1_CODEGEN_HOST_METHODS
    assert len(native) == len(methods) and set(static) <= set(native)
    for name,parameters in expected.items():
        assert name in L1_CODEGEN_HOST_METHODS
        assert tuple(p['name'] for p in static[name]['call_sig']) == parameters
        assert static[name]['call_sig'] == native[name]['call_sig']
    assert static['_extern_cleanup_block']['call_sig'][-1]['has_default']


def test_mixed_c_string_call_does_not_root_explicit_raw_pointer(tmp_path):
    body = _body(_compile(tmp_path, '''
mixed = extern("c_string_raw_probe", (c_str, c_ptr), c_int64)
def probe(text: str, raw: c_ptr) -> int:
    return mixed(text, raw)
'''), "probe")
    assert "@c_string_raw_probe(" in body
    assert body.count("@py_str_utf8(") == 1
    assert not _LEASE.search(body)
    assert not re.search(r"ptrtoint ptr %raw",body)
    assert not re.search(r"@pcc_gc_store_root\([^\n]*, ptr %raw",body)


def _block(body, label):
    match = re.search(r"(?ms)^" + re.escape(label) + r":\n(.*?)(?=^[\w.]+:|\Z)", body)
    assert match, label
    return match[1]


def test_foreign_call_raises_the_exception_it_left_pending(tmp_path):
    """A c_abi_export callback that raised, or a runtime helper that failed,
    leaves its exception pending when the foreign function returns. The call
    raises it there, after releasing its operand roots, as a Python call
    would; the code after the call does not run with it pending."""
    text = _compile(tmp_path, '''
only_object = extern("c_obj_callback_probe", (c_obj, c_ptr), c_obj)
counted = extern("c_int_callback_probe", (c_ptr,), c_int64)
def probe(value, callback: c_ptr):
    return only_object(value, callback)
def count(callback: c_ptr) -> int:
    return counted(callback)
def measure(left: str, right: str) -> int:
    return pair(left, right, 0)
''')
    for name, symbol, rooted in (
        ("probe", "c_obj_callback_probe", True),
        ("count", "c_int_callback_probe", False),
        ("measure", "c_string_pair_probe", True),
    ):
        body = _body(text, name)
        foreign = body.index("@" + symbol + "(")
        check = re.search(
            r"%(extern\.raised[\w.]*) = icmp ne i64 %extern\.pending[\w.]*, 0\n"
            r"\s*br i1 %\1, label %([\w.]+), label %([\w.]+)",
            body[foreign:],
        )
        assert check, name
        assert "@py_err_occurred(" in body[foreign:foreign + check.start()], name
        if rooted:
            # The raised edge releases each operand root before it leaves.
            assert foreign + check.start() < body.index("@pcc_gc_take_slot(", foreign), name
            assert "@pcc_gc_take_slot(" in _block(body, check[2]), name
    _assert_independent_extern_result(text, "c_obj_callback_probe", 1)


def test_c_obj_only_extern_roots_owner_across_callback(tmp_path):
    text = _compile(tmp_path, '''
only_object = extern("c_obj_callback_probe", (c_obj, c_ptr), c_obj)
def probe(value, callback: c_ptr):
    return only_object(value, callback)
''')
    body = _body(text, "probe")
    assert "@c_obj_callback_probe(" in body
    assert not _LEASE.search(body)
    _assert_independent_extern_result(text, "c_obj_callback_probe", 1)
    assert not re.search(r"ptrtoint ptr %callback\b", body)
    assert not re.search(r"@pcc_gc_store_root\([^\n]*, ptr %callback\)", body)
    assert "@py_str_utf8(" not in body
