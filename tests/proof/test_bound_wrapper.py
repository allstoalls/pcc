"""Ordered metadata forwarding for contextlib's dynamic decorators."""
import ast
import functools
from pathlib import Path
from types import FunctionType, MethodType

import pytest

from pcc.proof import bound_wrapper as proof
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(proof.__file__)


def test_metadata_copy():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    fields = [1, 2, 3, 4, 5, 6, 7]
    expected = [(field, 40 + field) for field in fields] + [(0, 19)]
    read = lambda owner: lambda field: owner + field
    assert proof.per_field(19, fields, lambda method: method + 21, read) == expected
    assert proof.resolved(19, 40, fields, read) == expected


@pytest.mark.parametrize("before, after", [
    ("value = read(source)", "value = read(method)"),
    ("*resolved(method, source, tail", "*resolved(source, method, tail"),
    ("return [(0, method)]\n        case [field, *tail]:\n            value = read(source)",
     "return [(0, source)]\n        case [field, *tail]:\n            value = read(source)"),
])
def test_reject_wrong_identity(before, after):
    source = PROOF.read_text()
    assert source.count(before) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), proof.__name__, source.replace(before, after))


@pytest.fixture
def implementation():
    path = PROOF.parents[1] / "stdlib" / "functools.py"
    tree = ast.parse(path.read_text())
    namespace = dict(MethodType=MethodType, FunctionType=FunctionType, partial=functools.partial)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in {
            "wraps", "update_wrapper", "_wrap_context", "_copy_wrapper",
        } or isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and (
            node.targets[0].id.startswith(("_stock_", "WRAPPER_"))
        ):
            exec(compile(ast.Module([node], []), str(path), "exec"), namespace)
    return namespace


class Example:
    def iterator(self):
        yield 1


@pytest.mark.parametrize("alter", ("stock", "partial", "wraps", "update_wrapper", "defaults"))
def test_only_stock_calls_read_the_function(implementation, alter):
    calls = []
    method = Example().iterator
    wrapped = implementation["_copy_wrapper"]

    def record(helper, original, source, assigned, updated):
        calls.append(source)
        return wrapped(helper, original, source, assigned, updated)

    def helper():
        pass

    implementation["_copy_wrapper"] = record
    if alter == "defaults":
        implementation["wraps"].__defaults__ = (("__self__",), ())
    elif alter != "stock":
        original = implementation[alter]
        implementation[alter] = lambda *args, **kw: original(*args, **kw)
    assert implementation["_wrap_context"](helper, method) is helper
    assert helper.__wrapped__ is method
    assert len(calls) == 1
    assert calls[0] is (method.__func__ if alter == "stock" else method)
    if alter == "defaults":
        assert helper.__self__ is method.__self__
