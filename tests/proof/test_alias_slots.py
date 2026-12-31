"""PEP 585 alias field identities and the native constructor's private roots."""
from pathlib import Path

import pytest

from pcc.proof import alias_slots as proof
from pcc.proof.selected_binary import words
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively
from tests.python.runtime_body_model import RUNTIME, load_functions

PROOF = Path(proof.__file__)


def test_call_and_slots():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    values = (5, 8, 3, 19)
    for index, identity in enumerate(values):
        assert proof.by_slot(index, values) == proof.by_name(index, *values) == identity


@pytest.mark.parametrize("before, after", [
    ("words([0, 1]", "words([1, 0]"),
    ("return third", "return last"),
    ("return second", "return first"),
])
def test_reject_different_arguments_or_fields(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), proof.__name__, source.replace(before, after))


@pytest.mark.parametrize("same, deferred, error", [
    (False, False, False), (True, False, False), (False, True, False), (False, False, True),
])
def test_production_constructor_roots(same, deferred, error):
    memory, frames, calls = {}, [], []
    base = iter(range(100, 500, 40))
    a, b = 13, 13 if same else 17

    def call(ctor, receiver, sources, count, out, loaded_method):
        assert frames == [("pcc_type_ctor_inputs_map", ctor), ("pcc_type_ctor_result_map", out)]
        assert memory[ctor] == 70 and not receiver and not loaded_method
        assert count == 2 and memory[out] == 0
        # Re-read a moved input through the registered slot.
        memory[ctor + 8] += 1000
        memory[ctor + 16] += 1000
        calls.append([memory[memory[sources + 8 * i]] for i in range(count)])
        memory[out] = 0 if error else 81
        return -1 if error else 0

    def leave(slot):
        assert frames.pop()[1] == slot

    ns = dict(C_POINTER_SIZE=8, ptr_add=lambda p, i: p + i, null=lambda: 0,
              stack_alloc=lambda size: next(base), global_addr=lambda name: name,
              store_ptr=lambda p, i, value: memory.__setitem__(p + i, value),
              pcc_gc_frame_enter=lambda name, pos: frames.append((name, pos)),
              pcc_gc_frame_leave=leave, pcc_gc_take_slot=memory.pop,
              pcc_gc_store_root=memory.__setitem__,
              py_obj_call_context_is_deferred=lambda: deferred, py_err_occurred=lambda: 0,
              _type_ctor_packed=lambda ctor, x, y: (ctor, x, y),
              py_obj_call_vector_borrowed_roots=call)
    load_functions(RUNTIME / "py_obj_ops_dispatch.py", ["_type_ctor_call"], ns)
    result = ns["_type_ctor_call"](70, a, b)
    assert not frames
    if deferred:
        assert result == (70, a, b) and not calls
    else:
        assert calls == [words([0, 1], a + 1000, b + 1000)]
        assert result == (0 if error else 81)
