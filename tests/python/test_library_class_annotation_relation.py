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
from pcc.frontends.python.types import DynType, PyFrontendError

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


@pytest.mark.parametrize("imports,qualifier", [
    ("import graphics as g", "g.shapes"),
    ("from graphics import shapes as sh", "sh"),
    ("import graphics.shapes", "graphics.shapes"),
])
def test_unavailable_imported_submodule_preserves_unknown_inheritance(imports, qualifier):
    source = USES_SHAPES.replace("import shapes as sh", imports).replace("sh.", qualifier + ".")
    type_infer.infer_module(parse_and_lift(source, "library.py", "library"))


@pytest.mark.parametrize("prefix", ["", "import shared as sh\n", "import shapes\nshapes = None\n"])
def test_unbound_qualifier_cannot_claim_a_similar_import_path(prefix):
    source = prefix + """class Leaf:
    pass
def chosen() -> shapes.Base:
    return Leaf()
"""
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        type_infer.infer_module(parse_and_lift(source, "library.py", "library"))


def test_a_value_of_an_unrelated_class_keeps_its_own_type():
    source = textwrap.dedent("""\
        class Marker:
            pass


        class Other:
            pass


        def pick():
            x: Marker = Other()
            return x
    """)
    module = type_infer.infer_module(parse_and_lift(source, "marker.py", "marker"))
    pick = next(statement for statement in module.body if getattr(statement, "name", None) == "pick")
    assert pick.body[0].value.ty.name == "Other" and isinstance(pick.body[0].targets[0].ty, DynType)


def test_standalone_from_import_can_be_a_numeric_alias(tmp_path):
    """An imported name may denote an alias such as pcc.proof.runtime.Nat."""
    (tmp_path / "provider.py").write_text("Count = int\n")
    program = tmp_path / "counted.py"
    program.write_text(
        "from provider import Count as Size\n"
        "def count() -> Size:\n    return 0\n"
    )
    output = tmp_path / "counted.ll"
    compile_python(str(program), str(output), emit_llvm_only=True, python_library=True)
    assert "user_counted_count" in output.read_text()


@pytest.mark.parametrize("rebound", ["Size = 42", "import other.Count as Size", "from elsewhere import *"])
def test_missing_class_information_requires_a_current_from_binding(rebound):
    source = f"from provider import Count as Size\n{rebound}\ndef f() -> Size:\n    return 0\n"
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        type_infer.infer_module(parse_and_lift(source, "library.py", "library"))


@pytest.mark.parametrize("mode", ["memory", "indexed"])
def test_known_from_import_cannot_stand_for_an_integer(tmp_path, mode):
    from tests.python.test_qualified_annotation_identity import _infer_consumer

    source = "from pkg.model import Module as Size\ndef f() -> Size:\n    return 0\n"
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        _infer_consumer(tmp_path, source, mode=mode)


@pytest.mark.parametrize("mode", ["memory", "indexed"])
def test_imported_hint_supplied_by_module_getattr_has_no_fixed_layout(tmp_path, mode):
    """https://docs.python.org/3/reference/datamodel.html#module.__getattr__"""
    from tests.python.test_qualified_annotation_identity import _infer_consumer

    provider = "def __getattr__(name):\n    return dict\n"
    source = "from provider import Options as Config\ndef f() -> Config:\n    opts: Config = {}\n    return opts\n"
    module = _infer_consumer(tmp_path, source, mode=mode, provider=provider)
    assert isinstance(module.body[-1].return_ty, type_infer.DynType)


@pytest.mark.parametrize("provider", [
    "class Options: pass\ndef __getattr__(name):\n    return dict\n",
    "def ordinary(name):\n    return dict\n",
])
def test_explicit_or_unprovided_names_do_not_get_dynamic_hints(tmp_path, provider):
    from tests.python.test_qualified_annotation_identity import _infer_consumer

    source = "from provider import Options as Config\ndef f() -> Config:\n    return 1\n"
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        _infer_consumer(tmp_path, source, provider=provider)


@pytest.mark.parametrize("mode", ["memory", "indexed"])
def test_a_star_import_binds_the_providers_callable_alias(tmp_path, mode):
    """https://docs.python.org/3.15/reference/simple_stmts.html#the-import-statement"""
    from tests.python.test_qualified_annotation_identity import _infer_consumer

    provider = """from typing import Callable, Union
Action = Union[Callable[[str], str], Callable[[], str]]
__all__ = ["Action"]
"""
    source = """from provider import *
def f() -> Action:
    def wrap(text):
        return text
    return wrap
"""
    module = _infer_consumer(tmp_path, source, provider=provider, mode=mode)
    assert isinstance(module.body[-1].return_ty, type_infer.DynType)


@pytest.mark.parametrize("provider", [
    "Action = str\n__all__ = []\n",
    "class Action: pass\n",
])
def test_a_star_import_requires_a_visible_value_alias(tmp_path, provider):
    from tests.python.test_qualified_annotation_identity import _infer_consumer

    source = "from provider import *\ndef f() -> Action:\n    return 1\n"
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        _infer_consumer(tmp_path, source, provider=provider)


def test_a_later_explicit_class_import_wins_over_a_star_alias(tmp_path):
    from tests.python.test_qualified_annotation_identity import _infer_consumer

    source = """from provider import *
from pkg.model import Module as Action
def f() -> Action:
    return 1
"""
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        _infer_consumer(tmp_path, source, provider="Action = str\n")


@pytest.mark.parametrize("mode", ["memory", "indexed"])
def test_imported_set_result_uses_the_providers_element_alias(tmp_path, mode):
    from tests.python.test_qualified_annotation_identity import _infer_consumer

    provider = """from typing import Literal
Mode = Literal["on", "off"]
def modes() -> set[Mode]:
    return {"on"}
"""
    source = """from provider import modes
class Mode: pass
def f():
    return modes()
"""
    result = _infer_consumer(tmp_path, source, provider=provider, mode=mode)
    item = result.body[-1].body[-1].value.ty.elem
    assert isinstance(item, type_infer.DynType)
