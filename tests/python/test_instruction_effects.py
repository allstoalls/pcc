"""One owner decides which lowered instructions may be erased, copied or moved.

docs/design/pcc-ir-optimization.md, case ``effects``. DCE, SimplifyCFG and jump
threading each kept a table of pure opcodes. SimplifyCFG's admitted division
and hoisted it above the branch that excludes a zero divisor.
"""

import pytest

from pcc.analysis.ownership.effects import function_effects, permits
from pcc.ir.optimization.jump_thread import _PURE_OPCODES
from pcc.ir.optimization.simplifycfg import simplify_cfg_text
from tests.owned_ir_validation import verify_ir_text


@pytest.mark.parametrize("instruction,erase,duplicate,move", [
    ("%r = add nsw i32 %a, %b", True, True, True),
    ("%r = icmp ult i64 %a, 7 ; call void @py_decref(ptr %p)", True, True, True),
    # Moving an address could carry it past the release that frees it.
    ("%r = getelementptr i8, ptr %p, i64 8", True, True, False),
    ("%r = ptrtoint ptr %p to i64", True, True, False),
    ("%r = select i1 %c, %Pair %a, %Pair %b", True, True, False),
    # Each instance is a slot, an edge choice or an arbitrary value.
    ("%r = alloca i64", True, False, False),
    ("%r = phi i64 [ %a, %left ], [ %b, %right ]", True, False, False),
    ("%r = freeze i64 %a", True, False, False),
    ("%r = load i64, i64* %p", True, False, False),
    ("%r = load atomic i64, ptr %p acquire, align 8", False, False, False),
    ("%r = atomicrmw add ptr %p, i64 1 seq_cst", False, False, False),
    ("%r = va_arg ptr %p, i64", False, False, False),
    ("%r = future_opcode i64 %a", False, False, False),
    ("add:", False, False, False),
    ("ret i64 %a", False, False, False),
    ("", False, False, False),
    ("%r = add i32 %a, %b\nstore i32 %r, ptr %p", False, False, False),
])
def test_effects_of_one_instruction(instruction, erase, duplicate, move):
    actual = [permits(action, instruction) for action in ("erase", "duplicate", "move")]
    assert actual == [erase, duplicate, move]


@pytest.mark.parametrize("operation,move", [
    ("udiv i32 %a, 3", True), ("urem i64 %a, -1", True),
    ("sdiv exact i32 %a, 4", True), ("srem i32 %a, -2, !dbg !4", True),
    ("sdiv i32 %a, %b", False), ("urem i32 7, %b", False),
    ("udiv i32 %a, 0", False), ("udiv i8 %a, 256", False),
    ("sdiv i32 %a, -1", False), ("srem i8 %a, 255", False),
])
def test_division_moves_only_with_a_divisor_that_cannot_trap(operation, move):
    assert permits("move", "%q = " + operation) is move
    # Neither action runs the division on a path that did not already run it.
    assert permits("erase", operation) and permits("duplicate", operation)


def test_calls_need_every_proof_and_are_only_erasable():
    call = "%r = call i64 @pure(i64 %a)"
    proof = {"memory(read)", "willreturn", "nounwind"}
    assert permits("erase", call, {"pure": proof})
    for missing in proof:
        assert not permits("erase", call, {"pure": proof - {missing}})
    assert not permits("erase", call, {"other": proof})
    assert not permits("erase", call + ' [ "deopt"(i64 %a) ]', {"pure": proof})
    assert not permits("duplicate", call, {"pure": proof})
    assert not permits("move", call, {"pure": proof})


@pytest.mark.parametrize("header,erase", [
    ("declare i32 @f(ptr byval(i32 (i32)*) %a, ptr readonly %b) #0", False),
    ("declare i32 @f(ptr byval(i32 (i32)*) %a, ptr readonly %b) #0 readonly", True),
    ('declare i32 @f(ptr %"name) readonly") #0 ; readonly', False),
    ("declare i32 @f(ptr dereferenceable(4) %a, ptr readonly %b #0", False),
    ("declare i32 @f(ptr %a) #0 memory(argmem: read, other: write)", False),
    ("declare i32 @f(ptr %a) #0 memory(none)", True),
])
def test_call_proof_is_scoped_to_the_complete_signature(header, erase):
    attrs = function_effects(header + '\nattributes #0 = { nounwind willreturn "readonly" }\n')
    assert permits("erase", "%r = call i32 @f(ptr %a)", attrs) is erase


def test_unknown_action_is_an_error():
    with pytest.raises(ValueError, match="hoist"):
        permits("hoist", "%r = add i32 %a, %b")


def test_jump_threading_copies_only_duplicable_operations():
    # A phi is resolved to its incoming value on the copied path.
    for opcode in _PURE_OPCODES - {"phi"}:
        assert permits("duplicate", f"%r = {opcode} i32 %a, %b"), opcode


_GUARDED = {
    "merge": """divide:
  %q = OPERATION
  br label %done
done:
  %r = phi i32 [ %q, %divide ], [ -1, %entry ]
  ret i32 %r
""",
    "chain": """divide:
  %q = OPERATION
  %s = add i32 %q, 1
  br label %done
done:
  %r = phi i32 [ %s, %divide ], [ -1, %entry ]
  ret i32 %r
""",
    "returns": """divide:
  %q = OPERATION
  ret i32 %q
done:
  ret i32 -1
""",
    "diamond": """divide:
  %q = OPERATION
  br label %done
other:
  %m = add i32 %n, 1
  br label %done
done:
  %r = phi i32 [ %q, %divide ], [ %m, %other ]
  ret i32 %r
""",
}


@pytest.mark.parametrize("shape", _GUARDED)
@pytest.mark.parametrize("operation,speculated", [
    ("sdiv i32 %n, %d", False), ("udiv i32 %n, %d", False),
    ("srem i32 %n, %d", False), ("urem i32 %n, %d", False),
    ("sdiv i32 %n, -1", False), ("sdiv i32 %n, 3", True), ("mul i32 %n, %d", True),
])
def test_simplifycfg_keeps_a_division_behind_its_guard(shape, operation, speculated):
    other = "other" if shape == "diamond" else "done"
    source = f"""define i32 @f(i32 %n, i32 %d) {{
entry:
  %ok = icmp ne i32 %d, 0
  br i1 %ok, label %divide, label %{other}
""" + _GUARDED[shape].replace("OPERATION", operation) + "}\n"
    result, _changed = simplify_cfg_text(source)
    verify_ir_text(result)
    entry = result.split("entry:\n")[1].split("\n  br ")[0].split("\n  ret ")[0]
    assert (operation in entry) is speculated, result
