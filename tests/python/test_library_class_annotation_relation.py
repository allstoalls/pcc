"""Annotation checks between classes whose schema the compile lacks.

A one-module ``--python-library`` compile reads another module's classes by
name and module only: it has neither their fields nor their bases. The
annotated-assignment and return checks rejected a subclass instance for a
base-class annotation, because no base was recorded to match (the library
compile of ``pcc/frontends/python/parser.py`` failed on
``result: pa.Expr = comparisons[-1]``). Without schema the relation is
unknown, so these checks accept it. Classes of the compiled module keep the
strict check even when they declare no fields and no bases.
"""

from __future__ import annotations

import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.types import PyFrontendError

SHAPES = """\
class Base:
    pass


class Leaf(Base):
    pass
"""

USES_SHAPES = """\
import shapes as sh


def chosen(items: list[sh.Leaf]) -> sh.Base:
    picked: sh.Base = items[-1]
    return picked


def returned(items: list[sh.Leaf]) -> sh.Base:
    return items[-1]
"""


def test_a_library_assigns_another_modules_subclass_to_its_base(tmp_path):
    (tmp_path / "shapes.py").write_text(SHAPES, encoding="utf-8")
    program = tmp_path / "uses_shapes.py"
    program.write_text(USES_SHAPES, encoding="utf-8")
    output = tmp_path / "uses_shapes.ll"
    compile_python(str(program), str(output), emit_llvm_only=True, python_library=True)
    text = output.read_text(encoding="utf-8")
    assert "user_uses_shapes_chosen" in text
    assert "user_uses_shapes_returned" in text


def test_unrelated_classes_of_the_compiled_module_stay_rejected():
    source = textwrap.dedent("""\
        class Marker:
            pass


        class Other:
            pass


        def pick():
            x: Marker = Other()
            return x
    """)
    with pytest.raises(PyFrontendError, match="cannot assign value of type 'Other'"):
        type_infer.infer_module(parse_and_lift(source, "marker.py", "marker"))
