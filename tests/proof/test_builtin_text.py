"""First-byte selection for builtin __doc__ and __text_signature__."""
from pathlib import Path

import pytest

from pcc.proof import builtin_text as proof
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively
from tests.python.runtime_body_model import RUNTIME, load_functions

PROOF = Path(proof.__file__)


def test_ordered_lookup():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    rows = [(0, 1, 11), (2, 1, 12), (0, 1, 13), (2, 3, 14)]
    for first in range(4):
        for rest in range(4):
            assert proof.within(proof.bucket(rows, first), rest) == proof.full(rows, first, rest)


@pytest.mark.parametrize("before, after", [
    ("[(rest, value), *bucket", "[(first, value), *bucket"),
    ("return bucket(tail, initial)", "return []"),
])
def test_unsafe_buckets_are_not_proved(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), proof.__name__, source.replace(before, after))


def _cstr(text):
    return text.encode("ascii") + b"\0"


def _model():
    ns = dict(cstr=_cstr, ptr_add=lambda p, n: p[n:], null=lambda: None,
              load_i8=lambda p, i: p[i], ptr_is_null=lambda p: int(p is None),
              py_str_new=lambda p, n: p[:n].decode("ascii"), strcmp=lambda a, b: int(a != b))
    load_functions(RUNTIME / "py_builtin_docs.py", ["pcc_builtin_doc"], ns)
    load_functions(RUNTIME / "py_obj_ops_dispatch.py", ["_type_special_kind"], ns)
    return ns


def test_generated_offsets_cover_each_record_and_only_its_prefix():
    runtime = _model()
    table = runtime["_builtins"]()
    entries = table[:-1].decode("ascii").split("\x02")
    assert entries.pop() == ""
    names = set()
    starts = {}
    offset = 0
    for entry in entries:
        name, signature, docstring = entry.split("\x01")
        assert name and name not in names
        names.add(name)
        start = starts.setdefault(ord(name[0]), offset)
        assert runtime["_builtin_start"](ord(name[0])) == table[start:]
        for number, text in ((1, signature), (2, docstring)):
            assert runtime["pcc_builtin_doc"](_cstr(""), _cstr(name), number) == (text or None)
        offset += len(entry) + 1
    assert offset == len(table) - 1
    assert len(names) > 100
    for first in set(range(128)) - starts.keys():
        assert runtime["_builtin_start"](first) == _cstr("")
    for name in ("", "fu", "function_", "__missing__", "0", "zlast"):
        assert runtime["pcc_builtin_doc"](_cstr(""), _cstr(name), 2) is None


def test_special_name_dispatch_is_exact():
    bound = """add and bool call contains delattr delitem dir eq format ge getattribute getitem getnewargs
        getstate gt hash iadd iand imul init ior isub iter ixor le len lt mod mul ne next or rand reduce
        reduce_ex repr reversed rmod rmul ror rsub rxor setattr setitem sizeof str sub xor""".split()
    plain = ["class_getitem", "doc", "init_subclass", "subclasshook"]
    special = _model()["_type_special_kind"]
    for name in bound + plain:
        word = "__" + name + "__"
        assert special(_cstr(word)) == (1 if name in bound else 2)
        for miss in (name, word[1:], word[:-1], word + "x"):
            assert special(_cstr(miss)) == 0
    for miss in ("", "_", "__", "__add__ __and__", "__le__ __len__", "__wrapped__", "__annotations__", "__code__", "__text_signature__"):
        assert special(_cstr(miss)) == 0
