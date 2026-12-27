"""Check root publication and exactly-once retirement of the displaced owner."""
from pathlib import Path

import pytest

from tests.python.runtime_body_model import load_functions
from tests.python.test_bulk_nonterminal_retirement import Model


@pytest.mark.parametrize("entry", ["pcc_gc_store_root", "pcc_gc_store_root_take"])
def test_null_root_address_has_no_effect(entry):
    ns = {"ptr_is_null": lambda ptr: ptr is None}
    source = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_obj.py"
    load_functions(source, {entry}, ns, local_helpers=False)
    assert ns[entry](None, object()) is None


@pytest.mark.parametrize("count_at_cas", [1, 2, 3, 4])
def test_root_replacement_releases_once_when_other_owners_change(count_at_cas):
    model = Model()
    slot, replacement = 1000, 7  # A tagged replacement needs no retain.
    old = model.object(2000, 3)
    model.memory[slot] = old

    def race_once(pointer, offset, expected, desired, *orders):
        assert model.memory[slot] == replacement
        model.memory[old] = count_at_cas
        model.namespace["atomic_cas_i64"] = model.cas
        return model.cas(pointer, offset, expected, desired, *orders)

    def decref(pointer):
        assert pointer == old and model.memory[slot] == replacement
        model.memory[old] -= 1

    model.namespace.update(
        _gc0_owner_fast_path=lambda: 1,
        ptr_eq=lambda left, right: left == right,
        store_ptr=lambda pointer, offset, value: model.memory.__setitem__(pointer + offset, value),
        atomic_cas_i64=race_once,
        py_decref=decref,
    )
    source = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_obj.py"
    load_functions(source, {"pcc_gc_store_root", "_pcc_gc_store_root_counted"}, model.namespace, local_helpers=False)
    model.namespace["pcc_gc_store_root"](slot, replacement)
    assert model.memory[slot] == replacement
    assert model.memory[old] == count_at_cas - 1
