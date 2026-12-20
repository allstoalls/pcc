"""typing.NamedTuple class syntax and tuple behavior (typing spec, NamedTuples)."""
from __future__ import annotations

import subprocess
import sys

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_dependency_closure import _source_absolute_imports_for_discovery
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


SOURCE = """from typing import NamedTuple as NT
import typing as t

class Pair(NT):
    first: int
    second: str

class Factors(t.NamedTuple):
    U: object
    S: object
    Vh: object

item = object()
pair = Pair(second="right", first=42)
print(pair, type(pair) is Pair, isinstance(pair, tuple))
print(pair.first, pair.second, pair[0], pair[-1], tuple(pair))
print(Pair._fields, Pair.__match_args__, Pair.__module__)
print(pair._replace(first=11), pair._asdict())
v = Factors(item, pair, item)
left, middle, right = v
print(v.U is left, middle is pair, v.Vh is item, left is right, len(v))
try:
    Pair(1)
except TypeError:
    print("missing field")
try:
    Pair(1, "x", first=2)
except TypeError:
    print("duplicate field")
"""


@pytest.mark.parametrize("header,base", [
    ("from typing import NamedTuple", "NamedTuple"),
    ("from typing import NamedTuple as NT", "NT"),
    ("import typing", "typing.NamedTuple"),
    ("import typing as t", "t.NamedTuple"),
])
def test_namedtuple_fields_keep_order_without_evaluating_the_annotation(header, base):
    source = header + "\nclass Result(" + base + "):\n    z: Array[Any]\n    a: pkg.Array\n"
    module = parse_and_lift(source, "results.py", "results")
    statement = module.body[-1]
    assert isinstance(statement, pa.Assign)
    assert statement.targets[0].ident == "Result"
    assert isinstance(statement.value, pa.Call)
    assert tuple(field.value for field in statement.value.args[1].elems) == ("z", "a")
    assert "collections" in _source_absolute_imports_for_discovery(source)


@pytest.mark.parametrize("source", [
    "from typing import Optional\nclass NamedTuplePair: pass\n",
    "from typing import NamedTuple\nx = 1\n",
    "class NamedTuple: pass\n",
    "from typing import Any\nclass Pair:\n    label = 'NamedTuple'\n",
])
def test_unrelated_annotations_do_not_require_collections(source):
    assert "collections" not in _source_absolute_imports_for_discovery(source)


@pytest.mark.parametrize("source", [
    "class NamedTuple: pass\nclass C(NamedTuple):\n    x: int\n",
    "from typing import NamedTuple as NT\nNT = other\nclass C(NT):\n    x: int\n",
    "class C(NT):\n    x: int\nfrom typing import NamedTuple as NT\n",
    "import typing as t\nclass C(t.NamedTuple):\n    x: int\n    def f(self): return self.x\n",
    "from typing import NamedTuple\nclass C(NamedTuple):\n    x: int = 1\n",
])
def test_unproven_bases_or_body_effects_are_not_dropped(source):
    module = parse_and_lift(source, "results.py", "results")
    assert any(isinstance(node, pa.ClassDef) and node.name == "C" for node in module.body)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_namedtuple_program_matches_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    reference = subprocess.run(
        [sys.executable, "-I", "-c", SOURCE], capture_output=True, text=True, check=True, timeout=10,
    )
    assert not reference.stderr
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        SOURCE, reference.stdout, tmp_path, python_program_compiler, mode,
        explicit_owned_runtime, capfd, provenance_probe="2",
    )
