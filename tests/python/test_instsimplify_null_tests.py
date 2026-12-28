"""The optimizer answers whether the address of a field or a stack slot is null."""

import pytest

from pcc.ir.optimization.instsimplify import simplify_module_text


def _read(address: str) -> str:
    """What is left of the collector's read of a slot at ``address``."""
    text, _changed = simplify_module_text(f"""define ptr @read(ptr %p, i64 %n) {{
entry:
  %slot = {address}
  %value.null = icmp eq ptr %slot, null
  %value.slot = select i1 %value.null, ptr @.pcc.gc.null.slot, ptr %slot
  %value = load ptr, ptr %value.slot
  ret ptr %value
}}
""")
    return text


@pytest.mark.parametrize("address", [
    "alloca ptr",
    "alloca [3 x ptr], align 16",
    "getelementptr i8, ptr %p, i64 24",
    "getelementptr inbounds i8, ptr %p, i64 1",
])
def test_the_address_of_a_field_or_a_stack_slot_is_not_null(address):
    text = _read(address)
    assert "null" not in text and "load ptr, ptr %slot" in text


@pytest.mark.parametrize("address", [
    "getelementptr i8, ptr %p, i64 0",
    "getelementptr i8, ptr %p, i64 -8",
    "getelementptr i8, ptr %p, i64 %n",
    "getelementptr i8, ptr %p, i64 4294967296",
    "getelementptr ptr, ptr %p, i64 1",
    "load ptr, ptr %p",
])
def test_any_other_address_is_still_asked(address):
    text = _read(address)
    assert " = icmp eq ptr " in text and "select i1 %value.null, ptr @.pcc.gc.null.slot" in text


def test_the_opposite_question_has_the_opposite_answer():
    text, changed = simplify_module_text("""define i32 @f(ptr %p) {
entry:
  %a = getelementptr i8, ptr %p, i64 8
  %there = icmp ne ptr %a, null
  %answer = select i1 %there, i32 7, i32 9
  ret i32 %answer
}
""")
    assert changed and "ret i32 7" in text
