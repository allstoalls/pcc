"""The nonmoving relocation-read compatibility entry is identity for every input."""
from pathlib import Path

import pytest
from tests.python.runtime_body_model import load_functions


@pytest.mark.parametrize("value", [0, 7, 4096, 1048576])
def test_relocation_read_keeps_an_opaque_address_without_header_access(value):
    ns = {"ptr_is_null": lambda p: p == 0, "is_tagged_int": lambda p: p & 1}
    load_functions(Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_gc_forwarding_identity.py",
                   {"pcc_gc_note_relocation_read"},ns,local_helpers=False)
    assert ns["pcc_gc_note_relocation_read"](value) == value
