"""NEW-ref ownership contracts for exact-container subscripts.

The getitem result is a new reference held in a register; the one collector
neither moves objects nor needs a temporary root for it. These checks follow
where that reference goes: into a local, into the return, or released once
after a scalar read.
"""

from __future__ import annotations

import re

import pytest

_BLOCK_RE = re.compile(
    r'(?ms)^(?P<label>(?:"[^"]+"|[-.$A-Za-z0-9_]+)):\n'
    r'.*?(?=^(?:"[^"]+"|[-.$A-Za-z0-9_]+):\n|\Z)'
)


def _generate_ir(
    source: str,
    *,
    module_name: str = "pcc.subscript_ownership_probe",
) -> str:
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    module = parse_and_lift(source, "<test>", module_name)
    typed = type_infer.infer_module(module)
    codegen = L1CodeGen(typed, ir_scaffold_mode="on")
    return str(codegen.generate(codegen.ast_module))


def _probe_body(
    ir_text: str,
    *,
    module_name: str = "pcc.subscript_ownership_probe",
) -> str:
    lowered_module_name = re.escape(module_name.replace(".", "_"))
    match = re.search(
        rf"define external [^{{\n]+ @user_{lowered_module_name}_probe"
        r"\([^\n]*\) \{(.*?)\n\}",
        ir_text,
        re.DOTALL,
    )
    assert match is not None, ir_text
    return match.group(1)


def _call_result(body: str, runtime_symbol: str) -> str:
    match = re.search(
        rf"(?P<value>%[-.A-Za-z0-9]+) = call [^\n]+ @{runtime_symbol}\(",
        body,
    )
    assert match is not None, body
    return match.group("value")


def _basic_block_at(body: str, offset: int):
    blocks = [match for match in _BLOCK_RE.finditer(body) if match.start() <= offset]
    containing = [match for match in blocks if offset < match.end()]
    assert len(containing) == 1, body
    return containing[0]


def _owned_local_slot(body: str, got: str) -> str:
    """The local slot the new reference ``got`` moves into, exactly once.

    The move is ``pcc_gc_store_root_take`` or a resolved store. From then on
    the local owns the value: ``got`` is never released itself, and the slot
    is cleared, which releases it, after the move.
    """
    escaped = re.escape(got)
    takes = list(re.finditer(
        rf"@pcc_gc_store_root_take\(ptr (?P<slot>%[-.A-Za-z0-9]+), ptr {escaped}\)", body))
    resolves = list(re.finditer(
        rf"(?P<value>%[-.A-Za-z0-9]+) = call ptr (?:\([^)]*\) )?"
        rf"@pcc_gc_resolve_owned_ptr\(ptr {escaped}\)", body))
    assert len(takes) + len(resolves) == 1, body
    if takes:
        slot, moved_at = takes[0].group("slot"), takes[0].start()
    else:
        resolved = resolves[0]
        store = re.search(
            rf"store ptr {re.escape(resolved.group('value'))}, ptr (?P<slot>%[-.A-Za-z0-9]+)",
            body[resolved.end():],
        )
        assert store is not None, body
        slot, moved_at = store.group("slot"), resolved.end() + store.start()
        owned = re.search(r"store i1 1, ptr %item\.owned", body[moved_at:])
        assert owned is not None, body
        assert _basic_block_at(body, moved_at).group("label") == _basic_block_at(
            body, moved_at + owned.start()).group("label")
    assert slot.startswith("%item.addr"), (slot, body)
    assert re.search(r"@pcc_gc_frame_enter(?:_lifo)?(?:_local)?(?:_mapped)?\([^\n]*ptr "
                     + re.escape(slot) + r"\)", body), body
    assert f"@pcc_gc_release(ptr {got})" not in body
    clears = [match.start() for match in re.finditer(
        rf"@pcc_gc_store_root\(ptr {re.escape(slot)}, ptr null\)", body)]
    assert any(position > moved_at for position in clears), body
    return slot


def _unboxed_then_released(body: str, got: str, unbox_symbol: str) -> None:
    """A scalar read unboxes the new reference, then releases it once."""
    unbox = re.search(rf"@{unbox_symbol}\(ptr {re.escape(got)}\)", body)
    assert unbox is not None, body
    release = f"@pcc_gc_release(ptr {got})"
    assert body.count(release) == 1, body
    release_at = body.index(release)
    assert unbox.start() < release_at
    assert _basic_block_at(body, unbox.start()).group("label") == _basic_block_at(
        body, release_at).group("label")


def _assert_owned_local_transfer(body: str, runtime_symbol: str) -> None:
    _owned_local_slot(body, _call_result(body, runtime_symbol))


def test_unannotated_exact_container_element_is_inferred_dynamic():
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.py_ast import Assign, DynType, FuncDef, Subscript

    module = parse_and_lift(
        "def probe(values: list) -> None:\n    item = values[0]\n",
        "<test>",
        "pcc.subscript_ownership_probe",
    )
    typed = type_infer.infer_module(module)
    probe = next(stmt for stmt in typed.body if isinstance(stmt, FuncDef))
    assignment = probe.body[0]
    assert isinstance(assignment, Assign)
    assert isinstance(assignment.value, Subscript)
    assert isinstance(assignment.value.ty, DynType)


@pytest.mark.parametrize(
    ("annotation", "index", "runtime_symbol"),
    (
        ("tuple", "0", "py_tuple_getitem"),
        ("list", "0", "py_list_getitem"),
        ("dict", '"key"', "py_dict_getitem"),
    ),
)
def test_raw_scaffold_exact_container_dyn_subscript_is_owned(
    annotation,
    index,
    runtime_symbol,
):
    body = _probe_body(_generate_ir(f"""
def probe(values: {annotation}) -> None:
    item = values[{index}]
""".lstrip()))

    assert f"@{runtime_symbol}(" in body
    assert "item.owned" in body
    _assert_owned_local_transfer(body, runtime_symbol)
    assert "@py_obj_getitem_i64(" not in body
    assert "@py_cpy_getitem(" not in body


@pytest.mark.parametrize(
    ("annotation", "index", "runtime_symbol", "unbox_symbol"),
    (
        ("tuple[int, ...]", "0", "py_tuple_getitem", "py_int_to_i64"),
        ("tuple[float, ...]", "0", "py_tuple_getitem", "py_float_to_f64_checked"),
        ("tuple[bool, ...]", "0", "py_tuple_getitem", "py_obj_truthy"),
        ("list[int]", "0", "py_list_getitem", "py_int_to_i64"),
        ("list[float]", "0", "py_list_getitem", "py_float_to_f64_checked"),
        ("list[bool]", "0", "py_list_getitem", "py_obj_truthy"),
        ("dict[str, int]", '"key"', "py_dict_getitem", "py_int_to_i64"),
        ("dict[str, float]", '"key"', "py_dict_getitem", "py_float_to_f64_checked"),
        ("dict[str, bool]", '"key"', "py_dict_getitem", "py_obj_truthy"),
    ),
)
def test_raw_scaffold_exact_container_scalar_subscript_releases_new_ref(
    annotation,
    index,
    runtime_symbol,
    unbox_symbol,
):
    body = _probe_body(_generate_ir(f"""
def probe(values: {annotation}) -> None:
    item = values[{index}]
""".lstrip()))

    item = _call_result(body, runtime_symbol)
    if unbox_symbol == "py_int_to_i64":
        # An int element stays a Python int object (arbitrary precision);
        # the local owns the new reference.
        _owned_local_slot(body, item)
    else:
        _unboxed_then_released(body, item, unbox_symbol)
    assert "@pcc_gc_pin(" not in body
    assert "@pcc_gc_unpin(" not in body
    assert "@py_obj_getitem_i64(" not in body
    assert "@py_cpy_getitem(" not in body

def test_owned_receiver_is_released_after_its_subscript_call():
    body = _probe_body(_generate_ir("""
def make_values() -> list[float]:
    return [1.0]

def probe() -> None:
    item = make_values()[0]
""".lstrip()))

    got = _call_result(body, "py_list_getitem")
    getitem = re.search(
        rf"{re.escape(got)} = call ptr \(ptr, i64\) "
        r"@py_list_getitem\(ptr (?P<receiver>%[-.A-Za-z0-9]+), i64 0\)",
        body,
    )
    assert getitem is not None, body
    receiver = re.escape(getitem.group("receiver"))
    normal = re.search(rf"@pcc_gc_release(?:_known)?\(ptr {receiver}\)", body[getitem.end():])
    assert normal is not None, body
    receiver_release = getitem.end() + normal.start()
    unbox = body.index(f"@py_float_to_f64_checked(ptr {got})")
    result_release = body.index(f"@pcc_gc_release(ptr {got})")
    assert getitem.start() < receiver_release < unbox < result_release
    # The subscript's error path releases the receiver too.
    assert len(re.findall(rf"@pcc_gc_release(?:_known)?\(ptr {receiver}\)", body)) == 2, body

@pytest.mark.parametrize(
    ("annotation", "index", "runtime_symbol"),
    (
        ("tuple[str, ...]", "0", "py_tuple_getitem"),
        ("list[str]", "0", "py_list_getitem"),
        ("dict[str, str]", '"key"', "py_dict_getitem"),
    ),
)
def test_raw_scaffold_exact_container_object_subscript_transfers_new_ref(
    annotation,
    index,
    runtime_symbol,
):
    body = _probe_body(_generate_ir(f"""
def probe(values: {annotation}) -> None:
    item = values[{index}]
""".lstrip()))

    assert "item.owned" in body
    _assert_owned_local_transfer(body, runtime_symbol)


def test_boxed_exact_int_subscript_transfers_new_ref_to_return_root():
    module_name = "user.subscript_ownership_probe"
    ir_text = _generate_ir(
        """
def probe(values: tuple[int, ...]) -> int:
    return values[0]
""".lstrip(),
        module_name=module_name,
    )
    body = _probe_body(
        ir_text,
        module_name=module_name,
    )

    item = _call_result(body, "py_tuple_getitem")
    assert re.search(
        r"define external ptr @user_user_subscript_ownership_probe_probe",
        ir_text,
    )
    assert not re.search(rf"@py_int_to_i64\([^\n]*{re.escape(item)}", body)
    assert f"@pcc_gc_release(ptr {item})" not in body
    # The new reference moves into the return root and is returned as is.
    stored = re.search(
        rf"@pcc_gc_store_return_root\(ptr (?P<root>%[-.A-Za-z0-9]+), ptr {re.escape(item)}\)",
        body,
    )
    assert stored is not None, body
    loaded = re.search(
        rf"(?P<value>%[-.A-Za-z0-9]+) = call ptr (?:\([^)]*\) )?"
        rf"@pcc_gc_load_ptr\(ptr null, ptr {re.escape(stored.group('root'))}\)",
        body,
    )
    assert loaded is not None, body
    returned = re.search(r"ret ptr (?P<value>%[-.A-Za-z0-9]+)", body)
    assert returned is not None, body
    assert returned.group("value") == loaded.group("value")
    assert stored.start() < loaded.start() < returned.start()
    assert f"@pcc_gc_release(ptr {loaded.group('value')})" not in body

def test_c_abi_module_exact_container_dyn_subscript_keeps_owned_result():
    ir_text = _generate_ir("""
from pcc.extern import c_abi_export

@c_abi_export("ownership_anchor")
def anchor() -> int:
    return 0

def probe(values: list) -> None:
    item = values[0]
""".lstrip())
    body = _probe_body(ir_text)

    assert "define external i64 @ownership_anchor()" in ir_text
    assert "item.owned" in body
    _assert_owned_local_transfer(body, "py_list_getitem")
