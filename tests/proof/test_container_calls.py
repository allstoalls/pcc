"""Primitive identity, order and multiplicity in container forwarding."""

from pathlib import Path

import pytest

from pcc.proof import container_calls as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(model.__file__)


def test_mutators_and_constructor_are_checked():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("before, after", [
    ("return [(4, args)]", "return [(4, [])]"),
    ("return [(3, [value])]", "return [(3, [value, value])]"),
    ("[(clear, []), *kernel", "[*kernel"),
    ("return [(2, [value])]", "return [(1, [value])]"),
    ("return [allocate]", "return [allocate, (9, [cls])]"),
    ("return [allocate, *kernel(is_set, True, [value])]", "return [allocate, *kernel(is_set, True, [cls])]"),
    ("return [allocate, *kernel(is_set, True, [value])]", "return [allocate, (9, [obj, value]), *kernel(is_set, True, [value])]"),
    ("if inherited(obj) or not changed:", "if not changed:"),
    ("if inherited(obj) or not changed:", "if True:"),
    ("return [allocate, (9, [obj, value])]", "return [allocate, (9, [value, obj])]"),
    ("return copy_span(storage, storage)", "return copy_span(storage, iteration)"),
    ("return copy_span(append(out, [item]), later)", "return copy_span(append(out, [item, item]), later)"),
])
def test_missing_clear_or_changed_call_is_rejected(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError) as rejected:
        Session()._check_source(str(PROOF), model.__name__, source.replace(before, after))
    assert rejected.value.line > source[:source.index("def same_call(")].count("\n")
