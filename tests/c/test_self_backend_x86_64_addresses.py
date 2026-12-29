"""Addresses that do not fit one x86-64 operand."""

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from tests.c.test_self_backend_x86_64_aggregate_stores import NATIVE_X86, _run_owned_program

LINUX = "x86_64-unknown-linux-gnu"

# The guarded access never runs; its displacement is beyond lea.
FAR_INDEX = """
@table = internal global [4 x [8 x i32]] zeroinitializer
@zero = global i32 0

define i32 @main() {
entry:
  %guard = load i32, ptr @zero
  %taken = icmp ne i32 %guard, 0
  br i1 %taken, label %far, label %done
far:
  %row = getelementptr [8 x i32], ptr @table, i64 INDEX
  %cell = getelementptr [8 x i32], ptr %row, i64 0, i64 0
  %value = load i32, ptr %cell
  ret i32 %value
done:
  ret i32 0
}
"""

# The low halves of two addresses differ by the distance of the objects.
NARROW_POINTER = """
@table = internal global [4 x i32] zeroinitializer

define i32 @main() {
entry:
  %local = alloca [4 x i32]
  %low = ptrtoint ptr %local to i32
  %next = getelementptr [4 x i32], ptr %local, i64 0, i64 2
  %high = ptrtoint ptr %next to i32
  %step = sub i32 %high, %low
  %base = ptrtoint ptr @table to i32
  %third = getelementptr [4 x i32], ptr @table, i64 0, i64 3
  %end = ptrtoint ptr %third to i32
  %span = sub i32 %end, %base
  %sum = add i32 %step, %span
  %wrong = icmp ne i32 %sum, 20
  %code = zext i1 %wrong to i32
  ret i32 %code
}
"""


@pytest.mark.parametrize("index", ["300000000000000000", "-300000000000000000", "67108864", "-67108865"])
def test_a_constant_index_may_exceed_lea(index):
    assert emit_owned_object(FAR_INDEX.replace("INDEX", index), LINUX).startswith(b"\x7fELF")


def test_a_pointer_narrows_to_32_bits():
    assert emit_owned_object(NARROW_POINTER, LINUX).startswith(b"\x7fELF")


@NATIVE_X86
@pytest.mark.parametrize("program", [
    pytest.param(FAR_INDEX.replace("INDEX", "300000000000000000"), id="far-index"),
    pytest.param(NARROW_POINTER, id="narrow-pointer"),
])
def test_programs_run(tmp_path, program):
    _run_owned_program(program, tmp_path)
