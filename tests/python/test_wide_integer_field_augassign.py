"""Python augmented assignment (reference 7.2.1) keeps arbitrary-precision integers."""

import contextlib
import io
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_shared_call_binding import _emit, _function


PROGRAM = '''class Mask:
    def __init__(self):
        self.bits: int = 0
        self.slots: dict[int, int] = {}

    def gather(self):
        for bit, index in self.slots.items():
            if index:
                self.bits |= bit

    def merge(self, value):
        self.bits |= value

    def next(self):
        self.bits += 1

    def steps(self):
        yield self.bits
        self.bits += 1
        yield self.bits

def main():
    m = Mask()
    m.slots = {1 << 63: 1, 1 << 94: 0, 1 << 122: 2}
    m.gather()
    print(m.bits)
    m.merge(1 << 135)
    m.next()
    print(m.bits)
    print(list(m.steps()))
    try:
        m.merge(None)
    except TypeError:
        print("unchanged", m.bits)

main()
'''
# Ordinary fields keep their Python semantics in a module that also uses
# machine primitives. The optimizer in pcc1 is one such module.
RAW = "from pcc.unsafe import null\n" + PROGRAM


@pytest.mark.parametrize("source", [PROGRAM, RAW], ids=["ordinary", "scaffold"])
def test_int_field_update_keeps_boxed_operands_and_the_receiver_layout(source):
    ir = _emit(source)
    assert "__pcc_vthread_delegate_pcc_exact_int_lhs" in ir
    assert "exact.int.lhs.frame.err" in ir
    for name in ("gather", "merge", "next"):
        body = _function(ir, "user_binding_Mask_" + name)
        assert "@py_instance_get_field_named(" in body
        assert "@py_instance_assign_field_named(" in body
        assert "@py_int_to_i64_lane(" not in body
        assert "@py_obj_getattr(" not in body
    assert "@py_obj_inplace_op(" in _function(ir, "user_binding_Mask_merge")


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ["pcc0", "pcc1"], indirect=True)
def test_wide_field_updates_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    assert sys.implementation.name == "cpython"
    expected = io.StringIO()
    with contextlib.redirect_stdout(expected):
        exec(RAW, {"__name__": "__main__"})
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        RAW, expected.getvalue(), tmp_path, python_program_compiler, mode,
        explicit_owned_runtime, capfd, provenance_probe="2",
    )
