"""Fixture-free owned-IR checks for authoritative call operand producers.

No native object, runtime archive, subprocess, or emitted program is built or
executed here. These are compiler protocol checks, not moving-GC qualification.
"""
from __future__ import annotations

import re
from dataclasses import replace

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python import parser as reference_parser
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.codegen.hoist_free_names import compute_free_names
from pcc.frontends.python.py_ast import BinOp, DynType, IntLit, IntType, Name, SetType
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.pipeline_ast_wire import (
    _py_ast_from_wire, _py_ast_node_replace, _py_ast_to_wire,
)
from pcc.ir.compat import ir
from tests.python.root_copy_ir import root_copy_calls
from tests.python.root_slot_contract import RootSlotContract


def _function_roots(module, function):
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel

    blocks = get_indexed_function_kernel(function).materialize_legacy_blocks(function)
    return RootSlotContract(blocks, module.globals_)


def _attribute_frame_counts(module):
    roots = [_function_roots(module, function) for function in module.functions
             if function.name.startswith("user_attribute_borrow_probe")]
    assert roots
    return tuple(sum(owner.called(ins, helper) for owner in roots for _, _, ins in owner.rows)
                 for helper in ("pcc_gc_frame_enter", "pcc_gc_frame_leave",
                                "pcc_gc_frame_enter_lifo", "pcc_gc_frame_leave_lifo"))


def _lifo_slots(roots):
    """Count all exact lexical registrations, independent of seed location.

    Some unchanged owners (for example call.ret.root) have entry allocas but
    are NULL-seeded at their call site before publishing a value and entering
    the frame. The entry-seeded operand contract is checked separately for
    the receiver owner whose removal this regression actually measures.
    """
    slots = [roots.slot(roots.args(ins)[1]) for _, _, ins in roots.rows
             if roots.called(ins, "pcc_gc_frame_enter_lifo")]
    assert slots, "expected actual lexical registrations, not an empty ABI counter"
    return slots


def _assert_lexical_take(roots, block, index, take):
    """The final take consumes the exact owner whose last parking call left."""
    # One collector: the take is pcc_gc_take_slot(slot) (item 2 (d)).
    assert roots.called(take, "pcc_gc_take_slot")
    assert (take.data[1].is_ptr and len(take.data[4]) == 1
            and take.data[4][0][0].is_ptr), "invalid take signature"
    slot = roots.slot(roots.args(take)[0])
    assert roots.require_owning(slot, allow_lifo=True) == (*slot, 1)
    enters = [ins for _, _, ins in roots.rows
              if roots.called(ins, "pcc_gc_frame_enter_lifo")
              and roots.slot(roots.args(ins)[1]) == slot]
    assert len(enters) == 1, "take needs its exact lexical registration"
    calls = [(position, ins) for position, ins in enumerate(block.instructions[:index])
             if ins.kind == "call"]
    assert calls, "take needs a preceding frame leave"
    position, leave = calls[-1]
    assert roots.called(leave, "pcc_gc_frame_leave_lifo"), "frame leave must be the last call before take"
    assert roots.slot(roots.args(leave)[0]) == slot, "take must leave the same physical slot"
    assert roots.frame_abi(leave)[1:] == roots.frame_abi(enters[0])[1:], "frame leave ABI does not match registration"
    assert not any(ins.kind == "store" and roots.slot(ins.data[3]) == slot
                   for ins in block.instructions[position + 1:index]), "owner overwritten between leave and take"
    # Includes all success/error returns and enforces physical identities,
    # matched ABI variants and reverse lexical retirement, not textual order.
    roots.assert_frame_exits(exact_abi=True)


class UnborrowedAttributeCodegen(L1CodeGen):
    """The former attribute receiver policy, as a narrow negative control."""

    def _emit_slot_call_attribute(self, expr, label):
        previous = getattr(self, "_unborrowed_attribute_label", None)
        self._unborrowed_attribute_label = label + ".receiver"
        try:
            return super()._emit_slot_call_attribute(expr, label)
        finally:
            self._unborrowed_attribute_label = previous

    def _emit_slot_call_operand(self, expr, label, borrow_stable=False, later=None):
        if label == getattr(self, "_unborrowed_attribute_label", None):
            borrow_stable, later = False, None
        return super()._emit_slot_call_operand(expr, label, borrow_stable, later=later)


def _attribute_emit(source, *, before=False):
    """Ordinary Python through production lowering, not SlotProbeCodegen."""
    from tests.owned_ir_validation import verify_ir_text

    typed = type_infer.infer_module(parse_and_lift(source, "attribute_borrow.py", "attribute_borrow"))
    generator = (UnborrowedAttributeCodegen if before else L1CodeGen)(typed, ir_scaffold_mode="on")
    generator._prefer_native_callable_values = True
    text = str(generator.generate(typed))
    verified = verify_ir_text(text)
    bodies = re.findall(r"^define [^\n]*@user_attribute_borrow_probe[^\n]*\{.*?^}",
                        text, re.M | re.S)
    assert bodies and all("strict.nolib.stub:" not in body and "@py_cpy_" not in body for body in bodies)
    return "\n".join(bodies), verified


def _assert_attribute_parameter_not_cleared(body, name="value"):
    for helper in ("pcc_gc_store_root", "py_cleanup_one_root_preserving_exception",
                   "py_cleanup_two_roots_preserving_exception"):
        assert not any(name + ".addr" in call for call in _calls(body, helper)), helper


def test_attribute_receiver_reuses_parameter_with_live_lookup_without_leases():
    source = "def probe(value):\n    return value.data + 1\n"
    before, _ = _attribute_emit(source, before=True)
    after, parsed = _attribute_emit(source)
    assert len(_calls(before, "py_obj_getattr")) == len(_calls(after, "py_obj_getattr")) == 1
    assert not _calls(before, "pcc_gc_borrowed_lease_acquire")
    # One collector: no address lease is taken (item 2 (d)).
    assert not _calls(after, "pcc_gc_borrowed_lease_acquire")
    copies = root_copy_calls(before, local=True, borrowed=True)
    assert len(copies) == 1 and copies[0].source.startswith("%value.addr")
    assert not root_copy_calls(after, local=True, borrowed=True)
    assert not _calls(after, "pcc_gc_root_copy_borrowed")
    assert not _calls(after, "pcc_gc_foreign_lease_release")
    _assert_attribute_parameter_not_cleared(after)
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from tests.python.root_slot_contract import RootSlotContract
    function = next(fn for fn in parsed.functions if fn.name == "user_attribute_borrow_probe")
    blocks = get_indexed_function_kernel(function).materialize_legacy_blocks(function)
    RootSlotContract(blocks, parsed.globals_).assert_frame_exits()


@pytest.mark.parametrize("source", [
    "def probe(value, other):\n    value = other\n    return value.data + 1\n",
    "def probe(value, values):\n    for value in values:\n        result = value.data + 1\n    return 0\n",
    "def probe(value):\n    alias = value\n    return alias.data + 1\n",
])
def test_attribute_receiver_is_read_where_a_private_name_keeps_it(source):
    before, before_module = _attribute_emit(source, before=True)
    after, after_module = _attribute_emit(source)
    assert len(_calls(before, "py_obj_getattr")) == len(_calls(after, "py_obj_getattr")) == 1
    assert len(root_copy_calls(before, local=True, borrowed=False)) == 1
    assert not root_copy_calls(after, local=True, borrowed=False)
    assert not root_copy_calls(after, local=True, borrowed=True)
    assert _attribute_frame_counts(after_module)[2] == _attribute_frame_counts(before_module)[2] - 1


@pytest.mark.parametrize("source", [
    "def probe(value):\n    def change(other):\n        nonlocal value\n        value = other\n    return value.data + 1\n",
    "def probe(value):\n    yield value.data + 1\n",
    "shared = None\ndef probe():\n    return shared.data + 1\n",
])
def test_attribute_unstable_receivers_keep_the_original_owning_policy(source):
    before, before_module = _attribute_emit(source, before=True)
    after, after_module = _attribute_emit(source)
    assert _calls(after, "py_obj_getattr")
    assert not _calls(after, "pcc_gc_borrowed_lease_acquire")
    for helper in ("pcc_gc_root_copy", "pcc_gc_root_copy_borrowed", "py_obj_getattr"):
        assert len(_calls(before, helper)) == len(_calls(after, helper)), helper
    before_frames = _attribute_frame_counts(before_module)
    assert before_frames[0] + before_frames[2] > 0
    assert _attribute_frame_counts(after_module) == before_frames
    for borrowed in (False, True):
        assert len(root_copy_calls(before, local=True, borrowed=borrowed)) == len(
            root_copy_calls(after, local=True, borrowed=borrowed)
        )


def test_attribute_exception_edges_keep_parameter_without_lease():
    source = """def probe(value):
    try:
        return value.data + 1
    except AttributeError:
        return 42
"""
    before, _ = _attribute_emit(source, before=True)
    after, parsed = _attribute_emit(source)
    assert len(_calls(before, "py_obj_getattr")) == len(_calls(after, "py_obj_getattr")) == 1
    # One collector: no address lease is taken (item 2 (d)).
    assert not _calls(after, "pcc_gc_borrowed_lease_acquire")
    assert not _calls(after, "py_cleanup_one_lease_preserving_exception")
    assert not _calls(after, "pcc_gc_foreign_lease_release")
    # The builtin handler uses its existing inline/tag match, not necessarily
    # the generic py_exc_matches helper. Its selected cleanup remains intact.
    assert len(_calls(before, "py_clear_exception")) == len(_calls(after, "py_clear_exception"))
    _assert_attribute_parameter_not_cleared(after)
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from tests.python.root_slot_contract import RootSlotContract
    function = next(fn for fn in parsed.functions if fn.name == "user_attribute_borrow_probe")
    blocks = get_indexed_function_kernel(function).materialize_legacy_blocks(function)
    RootSlotContract(blocks, parsed.globals_).assert_frame_exits()


def test_attribute_alias_keeps_its_owner_and_each_dynamic_lookup():
    source = """def probe(value):
    alias = value
    first = value.data + 1
    return first + alias.data
"""
    before, _ = _attribute_emit(source, before=True)
    after, _ = _attribute_emit(source)
    assert len(_calls(before, "py_obj_getattr")) == len(_calls(after, "py_obj_getattr")) == 2
    # One collector: no address lease is taken (item 2 (d)).
    assert not _calls(after, "pcc_gc_borrowed_lease_acquire")
    # The alias has the only other owner, and its slot holds the receiver
    # during the lookup: the call reads that slot and makes no second owner.
    assert not any(copy.source.startswith("%alias.addr") for copy in
                   root_copy_calls(after, local=True, borrowed=False))
    receiver = re.search(r"@py_obj_getattr\(ptr (%[^ ,]+)", _calls(after, "py_obj_getattr")[1]).group(1)
    assert re.search(re.escape(receiver) + r" = load ptr, ptr %alias\.addr", after)
    _assert_attribute_parameter_not_cleared(after)


def test_attribute_descriptor_and_getattribute_remain_live():
    source = """events = []
class Descriptor:
    @property
    def data(self):
        events.append('property')
        return 4
class Override:
    def __getattribute__(self, name):
        if name == 'data':
            events.append('override')
            return 8
        raise AttributeError(name)
def probe(value):
    return value.data + 1
"""
    namespace = {}
    exec(source, namespace)
    assert namespace["probe"](namespace["Descriptor"]()) == 5
    assert namespace["probe"](namespace["Override"]()) == 9
    assert namespace["events"] == ["property", "override"]
    before, _ = _attribute_emit(source, before=True)
    after, _ = _attribute_emit(source)
    assert len(_calls(before, "py_obj_getattr")) == len(_calls(after, "py_obj_getattr")) == 1
    # One collector: no address lease is taken (item 2 (d)).
    assert not _calls(after, "pcc_gc_borrowed_lease_acquire")


def test_actual_packed_relocation_reader_elides_one_receiver_owner():
    """Real linker callee + real local exports; not a Stage1/native benchmark."""
    from pathlib import Path
    from pcc.frontends.python import py_ast
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.pipeline_closed_world import (
        _closed_world_boxed_int_functions, _closed_world_function_object_exports,
    )
    from tests.owned_ir_validation import verify_ir_text

    root = Path(__file__).resolve().parents[2]
    names = ("pcc.backend.native_object", "pcc.backend.macho_obj",
             "pcc.backend.macho_spec", "pcc.backend.self_backend_value_arena")
    paths = [str(root.joinpath(*name.split('.')).with_suffix('.py')) for name in names]
    parsed, exports, derived = build_closed_world_context(paths, names)
    external = {name: values for name, values in exports.items() if name != names[0]}
    typed = type_infer.infer_module(parsed[0], external_exports=external, derived_class_map=derived)
    functions = ("_packed_relocation_fields_at", "_relocation_fields_at", "_native_payload_reads_available")
    classes = ("PackedNativeObject", "PackedNativeSection", "PackedNativeSymbol", "NativeObjectError")
    selected = replace(typed, body=tuple(node for node in typed.body if (
        isinstance(node, (py_ast.Import, py_ast.ImportFrom, py_ast.Assign))
        or isinstance(node, py_ast.FuncDef) and node.name in functions
        or isinstance(node, py_ast.ClassDef) and node.name in classes
    )))
    bodies, owners = [], []
    for implementation in (UnborrowedAttributeCodegen, L1CodeGen):
        generator = implementation(selected, ir_scaffold_mode="on")
        generator._prefer_native_callable_values = True
        generator._module_source_path = paths[0]
        generator._skip_program_main = True
        generator._sibling_module_inits = names
        generator._native_module_exports = external
        generator._native_function_object_exports = _closed_world_function_object_exports(exports, names[0])
        generator._native_boxed_int_functions = _closed_world_boxed_int_functions(exports, names[0])
        text = str(generator._generate_initial_module())
        verified = verify_ir_text(text)
        found = re.findall(r"^define [^\n]*@user_pcc_backend_native_object__packed_relocation_fields_at\([^\n]*\).*?^}", text, re.M | re.S)
        assert len(found) == 1 and "strict.nolib.stub:" not in found[0] and "@py_cpy_" not in found[0]
        bodies.append(found[0])
        function = next(fn for fn in verified.functions
                        if fn.name == "user_pcc_backend_native_object__packed_relocation_fields_at")
        owners.append(_function_roots(verified, function))
    before, after = bodies
    # section.relocation_offset is a declared field of the typed parameter,
    # read from the live object in the receiver's operand root;
    # _RELOCATION.size is an attribute of a module value, looked up by name.
    for body in (before, after):
        assert len(_calls(body, "py_obj_getattr")) == 1
        assert len(re.findall(r"%call\.slot\.runtime[^\n]*@py_obj_get_declared_field\(", body)) == 1
    # The receiver is the only copy left: a binary operation reads a private
    # local operand in place.
    assert len(root_copy_calls(before, local=True, borrowed=True)) == 1
    assert not root_copy_calls(after, local=True, borrowed=True)
    # One collector: no address lease is taken (item 2 (d)).
    assert not _calls(after, "pcc_gc_borrowed_lease_acquire")
    assert not _calls(before, "pcc_gc_borrowed_lease_acquire")
    # Count every exact lexical frame, including unchanged call-site-seeded
    # return roots. Prove the specific removed receiver's entry-seeded owner
    # separately, rather than imposing that policy on unrelated roots.
    before_slots, after_slots = map(_lifo_slots, owners)
    assert len(after_slots) == len(before_slots) - 1
    section_copies = [copy for copy in root_copy_calls(before, local=True, borrowed=True)
                      if copy.source.startswith("%section.addr")]
    assert len(section_copies) == 1
    copied = owners[0].slot(section_copies[0].destination.lstrip("%"))
    assert before_slots.count(copied) == 1
    assert owners[0].require_owning(copied, allow_lifo=True) == (*copied, 1)
    assert not any(copy.source.startswith("%section.addr")
                   for copy in root_copy_calls(after, local=True, borrowed=True))
    sections = {owners[1].slot(ins.data[3]) for _, _, ins in owners[1].rows
                if ins.kind == "load" and str(ins.data[3]).startswith("section.addr")}
    assert sections
    assert not sections.intersection(after_slots), "borrowed parameter must not acquire a second lexical owner"
    for owner in owners:
        owner.assert_frame_exits(exact_abi=True)
    assert len(_calls(after, "pcc_gc_store_root")) == len(_calls(before, "pcc_gc_store_root")) - 1
    _assert_attribute_parameter_not_cleared(after, "section")


class SlotProbeCodegen(L1CodeGen):
    def _emit_call(self, expr):
        if isinstance(expr.func, Name):
            name = expr.func.ident
            if name == "slot_operand_probe":
                slot = self._emit_slot_call_operand(expr.args[0], "probe.operand")
                return self._take_slot_call_root(slot)
            if name == "slot_args_probe":
                slot = self._emit_slot_call_args_tuple(expr.args, "probe.args")
                return self._take_slot_call_root(slot)
            if name == "slot_kwargs_probe":
                _args, kwargs = self._slot_call_split_operands(expr)
                slot = self._emit_slot_call_kwargs_object(kwargs, None, expr.span, "probe.kwargs")
                return self._take_slot_call_root(slot)
            if name == "slot_cpy_probe":
                self._cpy_env_flags[expr.args[0].ident] = True
                return self._emit_slot_call_operand(expr.args[0], "probe.cpy")
            if name == "slot_raw_erased_probe":
                argument = replace(expr.args[0], ty=DynType(name="dyn"))
                return self._emit_slot_call_operand(argument, "probe.raw.erased")
            if name == "slot_late_probe":
                slot = self._new_slot_call_root("probe.late")
                value = self.builder.call(self.runtime["py_list_new"], [ir.Constant(ir.IntType(64), 0)])
                self.builder.call(self.runtime["py_err_occurred"], [])
                self._publish_slot_call_owned(slot, value, label="late test result")
        return super()._emit_call(expr)


def _emit(source):
    module = type_infer.infer_module(parse_and_lift(source, "slot_operand.py", "slot_operand"))
    codegen = SlotProbeCodegen(module, ir_scaffold_mode="on")
    return str(codegen.generate(module))


def _probe_function(text):
    # Callable/cache metadata is a separate emitted owner. These checks
    # describe the user probe's operand contract, not whole-module counts.
    body = re.search(r"^define [^\n]*@user_slot_operand_probe\([^\n]*\).*?^}", text, re.M | re.S)
    assert body is not None
    return body.group(0)


def _calls(text, name):
    return re.findall(r"[^\n]*\bcall\b[^\n]*@" + re.escape(name) + r"\([^\n]*", text)


def _with_slot_origins(text, call):
    for result, source in re.findall(r"(%[^ ]+) = bitcast ptr ([^ ]+) to ptr", text):
        call = call.replace(result + ")", source + ")").replace(result + ",", source + ",")
    return call


def test_parameter_operand_copies_authoritative_borrowed_root():
    text = _emit("""def probe(value):
    return slot_operand_probe(value)
""")
    text = _probe_function(text)
    copies = root_copy_calls(text, local=True, borrowed=True)
    assert len(copies) == 1
    assert copies[0].source.startswith("%value.addr")
    assert "probe.operand" in copies[0].destination
    assert not _calls(text, "pcc_gc_root_copy")
    assert not _calls(text, "pcc_gc_root_copy_borrowed")
    # This probe returns the copied owner directly; it has no raw-argument
    # consumer and therefore no address transaction to acquire or retire.
    assert not _calls(text, "pcc_gc_foreign_lease_acquire")
    assert not _calls(text, "pcc_gc_foreign_lease_release")
    rebound = _emit("""def probe(value):
    value = [1]
    return slot_operand_probe(value)
""")
    rebound = _probe_function(rebound)
    assert any(copy.source.startswith(("%value.addr", "%value.for.obj.addr")) for copy in
               root_copy_calls(rebound, local=True, borrowed=False))
    assert not root_copy_calls(rebound, local=True, borrowed=True)
    assert not _calls(rebound, "pcc_gc_root_copy_borrowed")


def test_global_and_class_operands_copy_existing_slots():
    text = _emit("""shared = [1]
class Box:
    pass
def probe():
    first = slot_operand_probe(shared)
    return slot_operand_probe(Box)
""")
    text = _probe_function(text)
    copies = _calls(text, "pcc_gc_root_copy")
    assert len(copies) == 2
    assert any("shared" in _with_slot_origins(text, call) for call in copies)
    assert any("Box" in _with_slot_origins(text, call) for call in copies)


def test_generator_splat_publishes_call_before_cleanup():
    text = _emit("""def items():
    yield (1, 2)
def probe():
    return slot_args_probe(*items())
""")
    # The one splat is the argument tuple: no list collects its items.
    assert _calls(text, "py_tuple_loop_source")
    assert not _calls(_probe_function(text), "py_list_new")
    # The precise returned owner is immediately stored. The old call-ret
    # retain/root/unregister route cannot appear between return and store.
    match = re.search(r"(%[^ ]+) = call ptr[^\n]*@user_[^\n(]*_items\([^\n]*\n([^\n]+)", text)
    assert match is not None, [line for line in text.splitlines() if "call" in line and "items" in line]
    assert "store ptr " + match.group(1) in match.group(2)
    assert "probe.args.item" in match.group(2)


def test_nested_literal_operands_use_slot_producers():
    text = _emit("""def item():
    return 4
def probe():
    return slot_operand_probe(([1, 2], {'answer': 3}, {item(), 5}))
""")
    assert _calls(text, "py_list_append")
    assert _calls(text, "py_dict_set")
    assert _calls(text, "py_set_add")
    constructors = _calls(_probe_function(text), "py_tuple_from_owned_roots")
    assert len(constructors) == 1 and "i64 3" in constructors[0]
    assert not _calls(_probe_function(text), "py_tuple_set_item")
    assert not _calls(_probe_function(text), "py_tuple_from_list")
    assert not root_copy_calls(text, borrowed=True)
    # One collector: no address lease is taken (item 2 (d)).
    assert "call.slot.argument.lease" not in text
    # An explicit sequence argument is evaluated completely before set()
    # hashes its first member. In particular, a raising a.__hash__ must not
    # prevent effect() from running. Keep the independent review's exact
    # list reduction, and cover the equivalent tuple constructor too.
    for sequence in ("[a, effect()]", "(a, effect())"):
        explicit = _emit("""def effect():
    print("effect")
    return 2
def probe(a):
    return slot_operand_probe(set(""" + sequence + "))\n")
        constructors = _calls(explicit, "py_set_from_iterable")
        assert len(constructors) == 1
        effect = re.search(r"[^\n]*\bcall\b[^\n]*@user_[^\n(]*_effect\([^\n]*", explicit)
        assert effect is not None
        assert effect.start() < explicit.index(constructors[0])
        assert not _calls(explicit, "py_set_add")
        ordinary = _emit("""def effect():
    print("effect")
    return 2
def probe(a):
    return set(""" + sequence + ")\n")
        constructors = _calls(ordinary, "py_set_from_iterable")
        assert len(constructors) == 1
        effect = re.search(r"[^\n]*\bcall\b[^\n]*@user_[^\n(]*_effect\([^\n]*", ordinary)
        assert effect is not None
        assert effect.start() < ordinary.index(constructors[0])
        assert not _calls(ordinary, "py_set_add")
    source = "literal = {1, 2}\nexplicit = set([1, 2])\n"
    lifted = (
        parse_and_lift(source, "set_literal.py", "set_literal"),
        reference_parser.parse(source, "set_literal.py"),
    )
    for module in lifted:
        typed = type_infer.infer_module(module)
        restored = _py_ast_from_wire(_py_ast_to_wire(typed))
        assert restored.body[0].value.is_set_literal
        assert isinstance(restored.body[0].value.ty, SetType)
        assert not restored.body[1].value.is_set_literal
        literal = restored.body[0].value
        assert replace(literal, ty=DynType(name="dyn")).is_set_literal
        assert _py_ast_node_replace(literal, {"ty": DynType(name="dyn")}).is_set_literal
        # Older wire inputs have no provenance and must remain ordinary calls.
        old_wire = _py_ast_to_wire(restored.body[1].value)
        del old_wire["fields"]["is_set_literal"]
        assert not _py_ast_from_wire(old_wire).is_set_literal
    shadowed = _emit("""def set(value):
    return 99
def probe():
    first = slot_operand_probe({1, 2})
    return ({3, 4}, first)
""")
    # The operand is filled item by item, the other display from its table.
    assert len(_calls(shadowed, "py_set_add")) == 2
    assert len(_calls(shadowed, "py_set_from_static_items")) == 1
    probe = re.search(r"^define [^\n]*@user_[^\n(]*_probe\([^\n]*\) \{(.*?)^\}", shadowed, re.M | re.S)
    assert probe is not None
    shadow_calls = re.findall(r"\bcall\b[^\n]*@user_[^\n(]*_set\(", probe.group(1))
    assert not shadow_calls
    unsafe_shadow = _emit("""from pcc.unsafe import null as set
def probe():
    return slot_operand_probe({1, 2})
""")
    assert len(_calls(unsafe_shadow, "py_set_add")) == 2
    for prefix in ("def set(value):\n    return 99\n", "from pcc.unsafe import null as set\n"):
        source = prefix + "def probe():\n    return {1, 2}\n"
        for module in (
            parse_and_lift(source, "set_shadow.py", "set_shadow"),
            reference_parser.parse(source, "set_shadow.py"),
        ):
            typed = type_infer.infer_module(module)
            literal = typed.body[-1].body[0].value
            assert literal.is_set_literal
            assert isinstance(literal.ty, SetType)
    for display, expected in (
        ("{value}", ("value",)),
        ("set([value])", ("set", "value")),
        ("len(value)", ("len", "value")),
    ):
        module = parse_and_lift(
            "def inner():\n    return " + display + "\n", "set_capture.py", "set_capture",
        )
        captured = compute_free_names(
            module.body[0], (), None, ("set", "len", "value"), (), (), {}, False, {},
        )
        assert captured == expected
    early_hash_error = _emit("""class First:
    def __hash__(self):
        raise ValueError("hash first")
def effect():
    print("effect")
    return 2
def probe():
    a = First()
    return slot_operand_probe(set([a, effect()]))
""")
    constructor = _calls(early_hash_error, "py_set_from_iterable")
    assert len(constructor) == 1
    effect = re.search(r"[^\n]*\bcall\b[^\n]*@user_[^\n(]*_effect\([^\n]*", early_hash_error)
    assert effect is not None
    assert effect.start() < early_hash_error.index(constructor[0])
    assert not _calls(early_hash_error, "py_set_add")


def test_keyword_mapping_merges_remain_owned_through_move():
    text = _emit("""def probe(mapping):
    return slot_kwargs_probe(first=1, **mapping, last=2)
""")
    text = _probe_function(text)
    # The first explicit group is already the private output. The mapping
    # and trailing explicit group still merge, each moving its completed
    # owner back into that oldest root before temporaries are retired.
    merges = _calls(text, "py_call_merge_kwargs_unique")
    moves = _calls(text, "pcc_gc_root_move")
    assert len(merges) == 2
    assert len(moves) == len(merges)
    assert len(_calls(text, "py_dict_new")) == 2
    borrowed = root_copy_calls(text, local=True, borrowed=True)
    assert len(borrowed) == 1
    assert borrowed[0].source.startswith("%mapping.addr")
    assert text.index(borrowed[0].line) < text.index(merges[0])


def test_cpython_parameter_never_enters_native_slot_copy():
    with pytest.raises(L1CodegenError, match="CPython name requires an output-slot bridge"):
        _emit("""def probe(value):
    return slot_cpy_probe(value)
""")


def test_stale_owned_result_fails_closed():
    # Keep the existing CI inventory node while extending its fail-closed
    # coverage to missing owners and bounded diagnostic rendering.
    _check_slot_call_rejection_identifies_source_without_accepting_borrowed_result()
    _check_slot_call_rejection_bounds_source_and_never_formats_arbitrary_values()
    for line, col in ((-1, 0), (0, -1), (True, 0), (0, True),
                      (2147483648, 0), (0, 2147483648)):
        _check_slot_call_rejection_rejects_invalid_source_coordinates(line, col)


def test_owned_result_outlives_calls_before_its_publication():
    # The one collector never moves an object and counts a reference held
    # only by an SSA value, so an owned result needs no first-store rule.
    text = _emit("""def probe():
    return slot_late_probe()
""")
    created = _calls(text, "py_list_new")[-1].split("=")[0].strip()
    between = text[text.index(created + " ="):]
    checked = between.index("@py_err_occurred(")
    stored = re.search(r"store \S+ " + re.escape(created) + r"\b", between)
    assert stored is not None and checked < stored.start()


def test_module_operand_leaves_root_before_nonparking_take():
    from tests.owned_ir_validation import verify_ir_text

    text = _emit("slot_operand_probe([1])\n")
    module = verify_ir_text(text)
    takes = []
    for function in module.functions:
        roots = _function_roots(module, function)
        takes.extend((roots, block, index, ins) for block, index, ins in roots.rows
                     if roots.called(ins, "pcc_gc_take_slot")
                     and roots.slot(roots.args(ins)[0])[0].startswith("probe.operand"))
    assert len(takes) == 1
    _assert_lexical_take(*takes[0])


def _frame_contract_fixture(*, lifo=True, suffix=""):
    from tests.owned_ir_validation import verify_ir_text

    kind = "_lifo" if lifo else ""
    enter = "pcc_gc_frame_enter" + kind + suffix
    leave = "pcc_gc_frame_leave" + kind + suffix
    module = verify_ir_text(f'''target triple = "x86_64-unknown-linux-gnu"
@map = internal constant i32 1
declare void @{enter}(ptr, ptr)
declare void @{leave}(ptr)
declare ptr @pcc_gc_take_slot(ptr)
define ptr @control() {{
entry:
  %owner = alloca ptr
  %other = alloca ptr
  store ptr null, ptr %owner
  store ptr null, ptr %other
  %alias = bitcast ptr %owner to ptr
  call void @{enter}(ptr @map, ptr %owner)
  call void @{leave}(ptr %alias)
  %value = call ptr @pcc_gc_take_slot(ptr %owner)
  ret ptr %value
}}
''')
    return _function_roots(module, module.functions[0])


def _mutated_frame_contract(roots, mutate, *, block_name="entry"):
    from types import SimpleNamespace

    blocks = [SimpleNamespace(name=block.name, instructions=list(block.instructions),
                              terminator=block.terminator) for block in roots.blocks]
    mutate(next(block.instructions for block in blocks if block.name == block_name))
    return RootSlotContract(blocks, roots.globals.values())


def _changed_instruction(ins, **fields):
    from types import SimpleNamespace

    data = list(ins.data)
    for key, value in fields.items():
        data[{"result_type": 1, "callee": 2, "arguments": 4}[key]] = value
    return SimpleNamespace(kind=ins.kind, data=tuple(data))


def test_frame_contract_checks_exact_family_signature_and_balanced_exits():
    for lifo in (False, True):
        for suffix in ("", "_mapped", "_local", "_local_mapped"):
            roots = _frame_contract_fixture(lifo=lifo, suffix=suffix)
            assert roots.assert_frame_exits(exact_abi=True) == {"entry": {True}}
            frames = [(index, ins) for _, index, ins in roots.rows
                      if roots.frame_abi(ins) is not None]
            assert len(frames) == 2
            (enter_index, enter), (leave_index, leave) = frames
            assert roots.frame_abi(enter) == (
                "pcc_gc_frame_enter" + ("_lifo" if lifo else ""),
                "_local" in suffix, "_mapped" in suffix,
            )
            for changed, diagnostic in (
                (_changed_instruction(leave, callee=leave.data[2] + "_not_an_abi"),
                 "return reached with active root frames"),
                (_changed_instruction(leave, arguments=()), "invalid frame call signature"),
                (_changed_instruction(leave, result_type=roots.blocks[0].instructions[-1].data[1]),
                 "invalid frame call signature"),
                (_changed_instruction(leave, arguments=((leave.data[4][0][0], "other"),)),
                 "LIFO order" if lifo else "no active registration"),
            ):
                mutated = _mutated_frame_contract(
                    roots, lambda instructions: instructions.__setitem__(leave_index, changed),
                )
                with pytest.raises(AssertionError, match=diagnostic):
                    mutated.assert_frame_exits(exact_abi=True)
            for other_suffix in ("", "_mapped", "_local", "_local_mapped"):
                if other_suffix == suffix:
                    continue
                other = "pcc_gc_frame_leave" + ("_lifo" if lifo else "") + other_suffix
                changed = _changed_instruction(leave, callee=other)
                mutated = _mutated_frame_contract(
                    roots, lambda instructions: instructions.__setitem__(leave_index, changed),
                )
                # Existing consumers opt into the old normalized-family
                # lifetime contract unless they explicitly request strict ABI.
                assert mutated.assert_frame_exits() == {"entry": {True}}
                with pytest.raises(AssertionError, match="ABI does not match registration"):
                    mutated.assert_frame_exits(exact_abi=True)
            missing = _mutated_frame_contract(roots, lambda instructions: instructions.pop(leave_index))
            with pytest.raises(AssertionError, match="return reached with active root frames"):
                missing.assert_frame_exits(exact_abi=True)
            duplicate = _mutated_frame_contract(roots, lambda instructions: instructions.insert(enter_index, enter))
            with pytest.raises(AssertionError, match="active root frames|entered twice"):
                duplicate.assert_frame_exits(exact_abi=True)
    _check_receiver_owner_with_callsite_seeded_return()


def _check_receiver_owner_with_callsite_seeded_return():
    """A real producer shape, not a claim about the un-attributed v2 slot.

    unary_call_lowering._call_user allocates call.ret.root in entry, seeds it
    at the call site, then publishes with store_root before lexical entry.
    Counting that frame must not call it an entry-seeded operand. The removed
    section receiver still needs the full original NULL/map/physical-slot
    proof, and both frames still need exact ABI pairing on every exit.
    """
    from types import SimpleNamespace
    from tests.owned_ir_validation import verify_ir_text

    module = verify_ir_text('''target triple = "x86_64-unknown-linux-gnu"
@map = internal constant i32 1
declare void @pcc_gc_frame_enter_lifo_local(ptr, ptr)
declare void @pcc_gc_frame_leave_lifo_local(ptr)
declare void @pcc_gc_store_root(ptr, ptr)
define void @control(ptr %value) {
entry:
  %receiver = alloca ptr
  %call.ret.root = alloca ptr
  %other = alloca ptr
  store ptr null, ptr %receiver
  store ptr null, ptr %other
  call void @pcc_gc_frame_enter_lifo_local(ptr @map, ptr %receiver)
  br label %body
body:
  store ptr null, ptr %call.ret.root
  call void @pcc_gc_store_root(ptr %call.ret.root, ptr %value)
  call void @pcc_gc_frame_enter_lifo_local(ptr @map, ptr %call.ret.root)
  call void @pcc_gc_store_root(ptr %call.ret.root, ptr null)
  call void @pcc_gc_frame_leave_lifo_local(ptr %call.ret.root)
  call void @pcc_gc_frame_leave_lifo_local(ptr %receiver)
  ret void
}
''')
    roots = _function_roots(module, module.functions[0])
    assert _lifo_slots(roots) == [("receiver", 0), ("call.ret.root", 0)]
    assert roots.require_owning("receiver", allow_lifo=True) == ("receiver", 0, 1)
    roots.assert_frame_exits(exact_abi=True)
    # Preserve the entry-only helper's boundary for all existing consumers.
    with pytest.raises(AssertionError, match="NULL initialization before entry"):
        roots.require_owning("call.ret.root", allow_lifo=True)
    entry = roots.blocks[0].instructions
    seed = next(index for index, ins in enumerate(entry)
                if ins.kind == "store" and roots.slot(ins.data[3]) == ("receiver", 0))
    registration = next(index for index, ins in enumerate(entry)
                        if roots.called(ins, "pcc_gc_frame_enter_lifo"))
    enter = entry[registration]
    for mutation, diagnostic in (
        (lambda instructions: instructions.pop(seed), "NULL initialization before entry"),
        (lambda instructions: instructions.insert(registration, instructions.pop(seed)),
         "NULL initialization before entry"),
        (lambda instructions: instructions.__setitem__(seed, SimpleNamespace(
            kind="store", data=entry[seed].data[:3] + ("other",))), "NULL initialization before entry"),
        (lambda instructions: instructions.__setitem__(registration, _changed_instruction(
            enter, arguments=((enter.data[4][0][0], "@missing"), enter.data[4][1]))),
         "constant i32 owning map"),
        (lambda instructions: instructions.__setitem__(registration, _changed_instruction(
            enter, arguments=(enter.data[4][0], (enter.data[4][1][0], "other")))),
         "exactly one covering owning registration"),
    ):
        mutated = _mutated_frame_contract(roots, mutation)
        with pytest.raises(AssertionError, match=diagnostic):
            mutated.require_owning("receiver", allow_lifo=True)
    frame_map = roots.globals["map"]
    for count in (0, -1, 2):
        altered = SimpleNamespace(name=frame_map.name, is_constant=True,
                                  type=frame_map.type, initializer=str(count))
        mutated = RootSlotContract(roots.blocks, (altered,))
        with pytest.raises(AssertionError, match="positive owning map|outside its alloca"):
            mutated.require_owning("receiver", allow_lifo=True)
    for position in (4, 5):
        mutated = _mutated_frame_contract(
            roots, lambda instructions: instructions.pop(position), block_name="body",
        )
        with pytest.raises(AssertionError, match="LIFO order|active root frames"):
            mutated.assert_frame_exits(exact_abi=True)
    mutated = _mutated_frame_contract(
        roots, lambda instructions: instructions.__setitem__(4, _changed_instruction(
            instructions[4], callee="pcc_gc_frame_leave_lifo_local_mapped")), block_name="body",
    )
    with pytest.raises(AssertionError, match="ABI does not match registration"):
        mutated.assert_frame_exits(exact_abi=True)


def test_lexical_take_contract_rejects_wrong_owner_and_parking_order():
    for suffix in ("", "_mapped", "_local", "_local_mapped"):
        roots = _frame_contract_fixture(suffix=suffix)
        block, index, take = next(row for row in roots.rows
                                 if roots.called(row[2], "pcc_gc_take_slot"))
        _assert_lexical_take(roots, block, index, take)
        leave_index = index - 1
        leave = block.instructions[leave_index]
        # Any other call between the leave and the take breaks the contract.
        other_call = _changed_instruction(leave, callee="pcc_gc_safepoint", arguments=())
        for mutation, diagnostic in (
            (lambda instructions: instructions.pop(leave_index), "last call before take"),
            (lambda instructions: instructions.insert(index, other_call), "last call before take"),
            (lambda instructions: instructions.__setitem__(leave_index, _changed_instruction(
                leave, arguments=((leave.data[4][0][0], "other"),))), "same physical slot"),
            (lambda instructions: instructions.__setitem__(index, _changed_instruction(
                take, arguments=((take.data[4][0][0], "other"),))),
             "exactly one covering owning registration"),
            (lambda instructions: instructions.insert(index, block.instructions[2]),
             "owner overwritten between leave and take"),
            (lambda instructions: instructions.__setitem__(index, _changed_instruction(
                take, arguments=())), "invalid take signature"),
        ):
            mutated = _mutated_frame_contract(roots, mutation)
            target = next(row for row in mutated.rows if mutated.called(row[2], "pcc_gc_take_slot"))
            with pytest.raises(AssertionError, match=diagnostic):
                _assert_lexical_take(mutated, *target)


def test_constructor_call_uses_slot_dispatch():
    text = _emit("""class Meta(type):
    def __call__(cls, value):
        return value
class Plain:
    def __init__(self, value):
        self.value = value
class Custom(metaclass=Meta):
    pass
class Inherited(Custom):
    pass
def probe(parts):
    first = Plain(*parts)
    second = Custom(*parts)
    third = Custom(3)
    fourth = Inherited(4)
    return slot_operand_probe((Plain(1), Custom(2), first, second, third, fourth))
""")
    # Two of them unpack. The others give their values in slots, with no tuple.
    assert len(_calls(text, "py_obj_call_unpacked_roots")) >= 2
    assert len(_calls(text, "py_obj_call_value_roots")) >= 4
    assert not _calls(text, "py_obj_call_method_kwargs")
    assert "ctor.unpack.result" in text


def test_classmethod_actual_cls_uses_slot_dispatch():
    text = _emit("""class Base:
    def __init__(self, value):
        self.value = value
    @classmethod
    def build(cls, parts):
        return cls(*parts)
class Meta(type):
    def __call__(cls, value):
        return value
class Child(Base, metaclass=Meta):
    pass
def probe():
    direct = Child(11)
    return Child.build((17,))
""")
    assert _calls(text, "py_obj_call_unpacked_roots") and _calls(text, "py_obj_call_value_roots")
    borrowed = root_copy_calls(text, local=True, borrowed=True)
    assert any(copy.source.startswith("%cls.addr") for copy in borrowed)
    assert not _calls(text, "py_obj_call_method_kwargs")


def test_raw_pointer_call_result_cannot_enter_managed_sink():
    prefix = """from pcc.extern import c_ptr
from pcc.unsafe import int_to_ptr
__pcc_runtime_port__ = True
def address() -> c_ptr:
    return int_to_ptr(4096)
"""
    with pytest.raises(L1CodegenError, match="raw pointer cannot be a slot-call operand"):
        _emit(prefix + "def probe():\n    return slot_operand_probe(address())\n")
    # Losing the call-site type must not erase the callee's raw ABI proof.
    with pytest.raises(L1CodegenError, match="raw-pointer ABI call cannot publish"):
        _emit(prefix + "def probe():\n    return slot_raw_erased_probe(address())\n")



def test_literal_integer_tree_publishes_every_result_before_cleanup():
    text = _emit("""def probe():
    return slot_operand_probe((-(1 << 100), ~((1 << 100) + 3),
                               +18446744073709551615, 3 ** 5,
                               (7 * 9 - 4) // 2, (19 % 7) >> 1,
                               (17 & 9) | (3 ^ 1)))
""")
    for name in ("shl", "neg", "xor", "add", "pow", "mul", "sub",
                 "floordiv", "mod", "shr", "and", "or"):
        calls = _calls(text, "py_int_" + name)
        assert calls, name
        for call in calls:
            result = re.search(r"(%[^ ]+) = call ptr", call)
            assert result is not None, call
            following = text[text.index(call) + len(call):].splitlines()[1]
            assert "store ptr " + result.group(1) in following, (call, following)
            assert ".operand" in following, following
    # Literals outside the tagged lane are static immortal objects
    # (1c0a63ab5), never parsed from text at run time.
    assert not _calls(text, "py_int_from_cstr")
    assert not _calls(text, "py_int_to_i64_lane")
    assert not _calls(text, "py_obj_invert")
    assert not _calls(text, "py_obj_neg")


def test_literal_integer_constructor_and_keyword_sinks():
    text = _emit("""class Row:
    def __init__(self, value, other=0):
        self.value = value
        self.other = other
def probe(value):
    return Row(*(value,), **{'other': -(1 << 100)})
""")
    assert _calls(text, "py_obj_call_unpacked_roots")
    assert _calls(text, "py_int_shl")
    assert _calls(text, "py_int_neg")
    nested = _emit("""def probe():
    return slot_kwargs_probe(first=[-(1 << 100)], second={'value': ~(3 + 4)})
""")
    assert _calls(nested, "py_int_neg")
    assert _calls(nested, "py_int_xor")
    assert _calls(nested, "py_dict_set")


def test_literal_integer_operator_errors_use_rooted_values():
    for expression, helper in (("7 // 0", "py_int_floordiv"), ("7 % 0", "py_int_mod")):
        text = _emit("def probe():\n    return slot_operand_probe(" + expression + ")\n")
        assert _calls(text, helper)
        assert re.search(r"(%[^ ]+) = load ptr, ptr %[^\n]+\n"
                         r"[^\n]*icmp eq ptr \1, null", text)
        assert "divres_null" in text
        assert "div.zero" in text
    for expression in ("1 << -1", "1 >> -(1 << 100)"):
        text = _emit("def probe():\n    return slot_operand_probe(" + expression + ")\n")
        assert _calls(text, "py_int_cmp")
        assert re.search(r"sext i32 %[^ ]+ to i64", text)
        assert "shift.neg" in text
        assert not _calls(text, "py_int_to_i64_lane")


def test_literal_unary_bool_plus_produces_integer():
    text = _emit("def probe():\n    return slot_operand_probe(+True)\n")
    text = _probe_function(text)
    # Identity-copying the bool would preserve the wrong runtime type.
    assert _calls(text, "py_int_add")
    assert not root_copy_calls(text, borrowed=False)
    for expression, helper in (("True & False", "py_obj_and"),
                               ("True | False", "py_obj_or"),
                               ("True ^ False", "py_obj_xor"),
                               ("(True | False) + 1", "py_obj_or"),
                               ("-(True & False)", "py_obj_and")):
        source = "def probe():\n    return slot_operand_probe(" + expression + ")\n"
        module = type_infer.infer_module(parse_and_lift(source, "slot_operand.py", "slot_operand"))
        operand = module.body[0].body[0].value.args[0]
        codegen = SlotProbeCodegen(module, ir_scaffold_mode="on")
        assert codegen._slot_call_literal_integer_kind(operand) == 0
        with pytest.raises(L1CodegenError, match="integer producer requires literal provenance"):
            codegen._emit_slot_call_literal_integer(operand, "unproven.bool.tree")
        text = _probe_function(_emit(source))
        produced = re.search(r"(%[^ ]+) = call ptr[^\n]*@" + helper + r"\([^\n]*\n([^\n]+)", text)
        assert produced is not None
        assert produced.group(2).lstrip().startswith("store ptr " + produced.group(1) + ",")
        assert not _calls(text, "py_int_to_i64_lane")


@pytest.mark.parametrize("source", (
    "def probe(value: int):\n    return slot_operand_probe(-value)\n",
    "def value() -> int:\n    return 4\ndef probe():\n    return slot_operand_probe(-value())\n",
    "class Value:\n    def __neg__(self):\n        return 4\ndef probe(value: Value):\n    return slot_operand_probe(-value)\n",
    "def probe(value):\n    return slot_operand_probe(-value)\n",
))
def test_generic_unary_uses_owned_dispatch_without_literal_integer_proof(source):
    module = type_infer.infer_module(parse_and_lift(source, "slot_operand.py", "slot_operand"))
    expression = module.body[-1].body[0].value.args[0]
    codegen = SlotProbeCodegen(module, ir_scaffold_mode="on")
    # An annotation, callback return annotation or user __neg__ does not
    # establish an exact integer. The primitive producer still rejects it.
    assert codegen._slot_call_literal_integer_kind(expression) == 0
    with pytest.raises(L1CodegenError, match="integer producer requires literal provenance"):
        codegen._emit_slot_call_literal_integer(expression, "unproven.integer")

    text = _probe_function(_emit(source))
    produced = re.search(r"(%[^ ]+) = call ptr[^\n]*@py_obj_neg\([^\n]*\n([^\n]+)", text)
    assert produced is not None
    assert "store ptr " + produced.group(1) in produced.group(2)
    assert "probe.operand" in produced.group(2)
    # One collector: no address lease is taken (item 2 (d)).
    assert not _calls(text, "pcc_gc_foreign_lease_acquire")
    assert not _calls(text, "pcc_gc_foreign_lease_release")
    assert not _calls(text, "py_int_neg")
    assert not _calls(text, "py_int_to_i64_lane")


@pytest.mark.parametrize("expression,helper,expected", (
    ("2 ** -1", None, 0.5),
    ("(2 ** -1) + 1", "py_obj_add", 1.5),
    ("1 + (2 ** -1)", "py_obj_add", 1.5),
    ("-(2 ** -1)", "py_obj_neg", -0.5),
))
def test_numeric_slot_negative_power_preserves_boxed_result(expression, helper, expected):
    from tests.python.test_dynamic_power_comparison_boundary import assert_rooted_power
    from tests.owned_ir_validation import verify_ir_text

    source = "def probe():\n    return slot_operand_probe(" + expression + ")\n"
    module = type_infer.infer_module(parse_and_lift(source, "slot_operand.py", "slot_operand"))
    operand = module.body[0].body[0].value.args[0]
    codegen = SlotProbeCodegen(module, ir_scaffold_mode="on")
    # A negative power is still not a proven integer tree. The generic
    # object-boundary producer now publishes the runtime's actual float
    # owner, so the former blanket compilation rejection is obsolete.
    assert codegen._slot_call_literal_integer_kind(operand) == 0
    with pytest.raises(L1CodegenError, match="integer producer requires literal provenance"):
        codegen._emit_slot_call_literal_integer(operand, "unproven.negative.power")

    text = _emit(source)
    verify_ir_text(text)
    body = _probe_function(text)
    assert len(assert_rooted_power(body)) == 1
    if helper is not None:
        produced = re.search(r"(%[^ ]+) = call ptr[^\n]*@" + helper
                             + r"\([^\n]*\n([^\n]+)", body)
        assert produced is not None
        assert produced.group(2).lstrip().startswith("store ptr " + produced.group(1) + ",")
    assert not _calls(body, "py_int_add")
    # This is the Python reference for the exact emitted source, not native
    # execution. The runtime source-body model separately checks 2 ** -1.
    namespace = {"slot_operand_probe": lambda value: value}
    exec(source, namespace)
    result = namespace["probe"]()
    assert type(result) is float and result == expected


def test_numeric_slot_direct_name_copies_authoritative_source_root():
    # Direct names copy their independently authoritative source root;
    # their numeric annotation is not a proof of an exact runtime kind.
    direct = _emit("def probe(value: int):\n    return slot_operand_probe(value)\n")
    direct = _probe_function(direct)
    owned = re.search(r"%value\.owned[^ ]* = alloca i1", direct) is not None
    copies = root_copy_calls(direct, local=True, borrowed=not owned)
    assert any(copy.source.startswith("%value.addr") for copy in copies)
    assert not root_copy_calls(direct, borrowed=owned)


def test_non_integer_binop_publishes_before_operand_cleanup():
    # Use runtime strings: two string literals fold before concat lowering.
    # Runtime object dispatch publishes its actual owner before releasing
    # either operand. The independent stale-result test remains a rejection.
    text = _emit("""def probe(left: str, right: str):
    return slot_operand_probe(left + right)
""")
    match = re.search(r"(%[^ ]+) = call ptr[^\n]*@py_obj_add\([^\n]*\n([^\n]+)", text)
    assert match is not None
    assert "store ptr " + match.group(1) in match.group(2)
    # One collector: no address lease is taken (item 2 (d)).
    assert not _calls(text, "pcc_gc_foreign_lease_acquire")
    assert not _calls(text, "pcc_gc_foreign_lease_release")


def test_literal_integer_producer_does_not_admit_machine_arithmetic():
    ordinary = _emit("""from pcc import i64, u64
def signed(value: i64) -> i64:
    return value + 1
def unsigned(value: u64) -> u64:
    return value << 1
""")
    assert "add i64" in ordinary
    assert "shl i64" in ordinary
    assert not _calls(ordinary, "py_int_add")
    assert not _calls(ordinary, "py_int_shl")
    # Even entirely literal children must not override explicit lane types.
    module = type_infer.infer_module(parse_and_lift("", "machine.py", "machine"))
    codegen = SlotProbeCodegen(module, ir_scaffold_mode="on")
    for name in ("pcc.i64", "pcc.u64"):
        machine = IntType(name=name)
        literal = IntLit(span=None, ty=machine, value=1)
        expr = BinOp(span=None, ty=machine, op="+", lhs=literal, rhs=literal)
        assert codegen._slot_call_literal_integer_kind(expr) == 0
    from inspect import Parameter, signature
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_METHODS
    from pcc.frontends.python.codegen._l1_codegen_static_methods import L1_CODEGEN_STATIC_METHODS
    from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports

    static = {entry["name"]: entry for entry in L1_CODEGEN_STATIC_METHODS}
    exports = _default_native_module_exports("pcc.frontends.python.codegen.layer1")
    native = {entry["name"]: entry for entry in exports["pcc.frontends.python.codegen.layer1"]["L1CodeGen"]["methods"]}
    for name, parameters in (
        ("_slot_call_literal_integer_kind", ("self", "expr")),
        ("_emit_slot_call_literal_integer", ("self", "expr", "label")),
    ):
        assert name in L1_CODEGEN_HOST_METHODS
        assert static[name] == native[name]
        assert tuple(item["name"] for item in static[name]["call_sig"]) == parameters
        assert all(item["kind"] == "pos" and not item["has_default"]
                   for item in static[name]["call_sig"])
        actual = signature(getattr(L1CodeGen, name)).parameters
        assert tuple(actual) == parameters
        assert all(item.kind == Parameter.POSITIONAL_OR_KEYWORD
                   and item.default == Parameter.empty for item in actual.values())


def test_original_integer_constructors_pipeline_ir_only(tmp_path, monkeypatch):
    from tests.python.test_ordinary_int_object_boundaries import CONSTRUCTORS
    from pcc.frontends.python.pipeline import compile_python
    from tests.owned_ir_validation import verify_ir_text

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "ordinary_int_constructors.py"
    output = source.with_suffix(".ll")
    source.write_text(CONSTRUCTORS)
    compile_python(str(source), str(output), emit_llvm_only=True, backend="self",
                   ir_scaffold_mode="on",
                   target_triple="x86_64-unknown-linux-gnu")
    text = output.read_text()
    verify_ir_text(text)
    assert _calls(text, "py_obj_call_unpacked_roots")
    assert _calls(text, "py_int_shl")
    assert _calls(text, "py_int_neg")
    for cls in ("Box", "Row"):
        signature = re.search(r"^define [^\n]*@user_[^\n]*_" + cls + r"___init__\([^\n]*", text, re.M)
        assert signature is not None
        assert "i64" not in signature.group(0), signature.group(0)



def test_literal_bool_integer_leaves_preserve_kernel_preconditions():
    for expression, helper in (
        ("True << 0", "py_int_shl"),
        ("False >> 0", "py_int_shr"),
        ("1 << True", "py_int_shl"),
        ("4 >> True", "py_int_shr"),
        ("True ** False", "py_int_pow"),
        ("2 ** True", "py_int_pow"),
        ("+True", "py_int_add"),
        ("-False", "py_int_neg"),
        ("~(+True)", "py_int_xor"),
        ("(True << 0) + 1", "py_int_add"),
    ):
        text = _emit("def probe():\n    return slot_operand_probe(" + expression + ")\n")
        text = _probe_function(text)
        assert _calls(text, helper), expression
        # Primitive shift/power kernels require actual int operands, not
        # bool headers which only some bigint conversion paths understand.
        assert not _calls(text, "py_bool_from_bit"), expression
        assert not _calls(text, "py_bool_from_i1"), expression
        assert re.search(r"inttoptr i64 (?:1|3) to ptr", text), expression
    bare = _emit("def probe():\n    return slot_operand_probe(True)\n")
    bare = _probe_function(bare)
    assert _calls(bare, "py_bool_from_bit")
    assert not _calls(bare, "py_int_add")
    for expression, helper in (("True & False", "py_obj_and"),
                               ("True | False", "py_obj_or"),
                               ("True ^ False", "py_obj_xor"),
                               ("(True | False) + 1", "py_obj_or")):
        # These stay bool-valued through their actual generic bitwise call;
        # they never enter the literal-only integer primitive above.
        text = _probe_function(_emit("def probe():\n    return slot_operand_probe(" + expression + ")\n"))
        produced = re.search(r"(%[^ ]+) = call ptr[^\n]*@" + helper + r"\([^\n]*\n([^\n]+)", text)
        assert produced is not None
        assert produced.group(2).lstrip().startswith("store ptr " + produced.group(1) + ",")
    for expression in ("~True", "(~False) + 1", "~(True & False)"):
        # The runtime warns of it (3.12), so no integer primitive does it.
        text = _probe_function(_emit("def probe():\n    return slot_operand_probe(" + expression + ")\n"))
        assert _calls(text, "py_obj_invert")
        assert not _calls(text, "py_int_xor")



# Diagnostic-only: unknown ownership still fails at the real operand boundary.
def _check_slot_call_rejection_identifies_source_without_accepting_borrowed_result():
    from pcc.frontends.python.py_ast import Call

    class BorrowedResultCodegen(SlotProbeCodegen):
        def _emit_call_arg_object(self, expr):
            if (isinstance(expr, Call) and isinstance(expr.func, Name)
                    and expr.func.ident == "unowned_result"):
                return self.builder.load(self.env["value"][0])
            return super()._emit_call_arg_object(expr)

    source = "def probe(value):\n    return slot_operand_probe(unowned_result())\n"
    module = type_infer.infer_module(parse_and_lift(source, "unowned_slot.py", "unowned_slot"))
    operand = module.body[0].body[0].value.args[0]
    codegen = BorrowedResultCodegen(module, ir_scaffold_mode="on")
    with pytest.raises(L1CodegenError) as caught:
        codegen.generate(module)
    message = str(caught.value)
    assert "slot-call operand has no authoritative source or owned result: Call" in message
    assert f"source={operand.span.file}:{operand.span.line}:{operand.span.col}" in message
    assert "callee=name source-owner=none result-sink=unpublished" in message
    assert "owned=0 scalar=0 permanent=0 pointer=1 cpython=0" in message
    assert "unowned_result" not in message
    assert not codegen._slot_call_result_sinks


def _check_slot_call_rejection_rejects_invalid_source_coordinates(line, col):
    from types import SimpleNamespace
    from pcc.frontends.python.codegen.call_object_lowering import _slot_call_rejection_detail

    expr = SimpleNamespace(span=SimpleNamespace(file="source.py", line=line, col=col))
    assert "source=unknown" in _slot_call_rejection_detail(expr, False, True)


def _check_slot_call_rejection_bounds_source_and_never_formats_arbitrary_values():
    from types import SimpleNamespace
    from pcc.frontends.python.codegen.call_object_lowering import _slot_call_rejection_detail

    class Unformattable:
        def __str__(self):
            raise AssertionError("diagnostic formatted an arbitrary object")

    invalid = SimpleNamespace(span=SimpleNamespace(file=Unformattable(), line=1, col=2))
    assert "source=unknown" in _slot_call_rejection_detail(invalid, False, False)
    path = "x" * 1000 + "\n\r\tsecret.py"
    expr = SimpleNamespace(span=SimpleNamespace(file=path, line=1, col=2))
    detail = _slot_call_rejection_detail(expr, True, False)
    assert "source=..." in detail and "???secret.py:1:2" in detail
    assert "\n" not in detail and "\r" not in detail and "\t" not in detail
    assert len(detail) < 450
    assert "callee=not-call" in detail


class _RuntimeErrorEdgeSelected(Exception):
    """Stop the synchronous control-flow model at its generated error edge."""


class _RootCallModel:
    """Execute the live nonmoving emitter's root and exception boundaries."""

    _slot_call_lease_acquire = L1CodeGen._slot_call_lease_acquire
    _slot_call_lease_release = L1CodeGen._slot_call_lease_release
    _slot_call_check_status = L1CodeGen._slot_call_check_status

    def __init__(self, *, pending, count):
        from types import SimpleNamespace

        self.slots = tuple(object() for _ in range(count))
        self.values = {slot: object() for slot in self.slots}
        self.original = object()
        self.pending = self.original if pending else None
        self.outer_seen = None
        self.output = None
        self.runtime_called = False
        self.error_checks = 0
        self._try_err_block = self.outer
        self._cpy_operand_cleanup_block = self.outer
        self._slot_call_borrowed_operands = {id(self.slots[-1]): self.slots[-1]}
        self.builder = SimpleNamespace(call=lambda fn, args, **kwargs: fn(*args),
                                       load=lambda slot, **kwargs: self.values[slot])
        self.module = SimpleNamespace(globals={"py_tls_exc_swap_slot": self.swap})
        # No lease helper is supplied: the production emitter must not call it.
        self.runtime = {"py_obj_add": self.produce}
        self.exception_owner = None

    def _current_try_err_block(self):
        return self._try_err_block

    def _fresh(self, name):
        return name

    def _as_gc_ptr(self, slot):
        return slot

    def _value_is_never_gc_object(self, slot):
        return False

    def produce(self, *values):
        self.runtime_called = True
        assert values == tuple(self.values[slot] for slot in self.slots)
        return 17

    def _publish_slot_call_owned(self, slot, value, label):
        self.output = value

    def _slot_call_note_published(self, slot):
        pass

    def swap(self, slot):
        self.exception_owner, self.pending = self.pending, self.exception_owner

    def _slot_call_cleanup_block(self, roots, target, leases=()):
        assert roots == ()
        assert all(isinstance(token, ir.Constant) and token.value == 0
                   for _, token in leases)
        return target

    def outer(self):
        self.outer_seen = self.pending
        raise _RuntimeErrorEdgeSelected

    def _emit_post_call_err_check(self, span):
        self.error_checks += 1
        if self.pending is not None:
            self._try_err_block()


@pytest.mark.parametrize("count", (1, 3))
@pytest.mark.parametrize("pending", (False, True))
@pytest.mark.parametrize("result_kind", ("scalar", "object", "iteration"))
def test_runtime_call_preserves_root_and_exception_owners(count, pending, result_kind):
    model = _RootCallModel(pending=pending, count=count)
    outer, cpy = model._try_err_block, model._cpy_operand_cleanup_block
    kwargs = ({"result_slot": object()} if result_kind == "object" else
              {"exception_slot": object()} if result_kind == "iteration" else {})
    before = dict(model.values)
    if pending and result_kind != "iteration":
        with pytest.raises(_RuntimeErrorEdgeSelected):
            L1CodeGen._slot_call_runtime_call(model, "py_obj_add", model.slots, **kwargs)
        assert model.outer_seen is model.original
    else:
        result = L1CodeGen._slot_call_runtime_call(model, "py_obj_add", model.slots, **kwargs)
        assert result == (None if result_kind == "object" else 17)
        if result_kind == "iteration":
            assert model.pending is None
            assert model.exception_owner is (model.original if pending else None)
    assert model.values == before
    assert model._try_err_block is outer and model._cpy_operand_cleanup_block is cpy
    assert model.runtime_called
    assert model.error_checks == (0 if result_kind == "iteration" else 1)
    assert model.output == (17 if result_kind == "object" else None)


def test_emitted_argument_leases_are_constant_and_need_no_cleanup(monkeypatch):
    # One collector: every argument lease is the constant token 0 and its
    # release the constant 0 (item 2 (d)), so no lease call, status branch or
    # lease cleanup is emitted for either operand.
    monkeypatch.setenv('PCC_DIRECT_INDEXED_KERNEL_CAPTURE', '0')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_KERNEL_EMIT', '0')
    checks = []
    original = L1CodeGen._slot_call_check_status

    def observe(self, status, operation, span=None):
        if operation in ('argument lease', 'argument lease release'):
            assert isinstance(status, ir.Constant) and status.value == 0, (operation, status)
            checks.append(operation)
        return original(self, status, operation, span)

    monkeypatch.setattr(L1CodeGen, '_slot_call_check_status', observe)
    text = _emit('def probe(left, right):\n    return slot_operand_probe(left + right)\n')
    body = _probe_function(text)
    assert _calls(body, 'py_obj_add')
    assert checks == []  # Do not even construct inert lease tokens.
    for helper in ('pcc_gc_foreign_lease_acquire', 'pcc_gc_borrowed_lease_acquire',
                   'pcc_gc_foreign_lease_release', 'py_cleanup_one_lease_preserving_exception'):
        assert not _calls(body, helper), helper
    assert '.lease.inert' not in body
