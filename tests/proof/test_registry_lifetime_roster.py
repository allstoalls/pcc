"""All direct registry mutations must have an explicit review row."""
import pytest
from pcc.proof import extract_registry_lifetime_roster as roster

def test_current_roster():
    rows=roster.verify_roster()
    assert len(rows)==20 and sum(r[3] for r in rows)==22

def test_unreviewed_aliased_register_is_rejected():
    file="py_file.py"
    source=(roster.ROOT/file).read_text()
    # Add a direct extern alias and a second mutation; the guard must count
    # its actual exported symbol rather than only the local spelling.
    source+='\nsecond_register = extern("pcc_gc_pointer_register", (c_ptr,), c_int64)\n'
    source+='\ndef added_mutation(o):\n    return second_register(o)\n'
    with pytest.raises(ValueError,match="changed managed registry mutation roster"):
        roster.verify_roster(overrides={file:source})
