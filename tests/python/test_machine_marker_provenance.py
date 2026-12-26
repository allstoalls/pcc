"""Machine-width annotations follow the binding that names them.

``pcc.i64`` and ``pcc.u64`` give a value wrapping machine arithmetic. Only an
annotation that resolves to those pcc markers may select it. A name that a
scope rebinds, such as ``i64 = int`` or ``class Local: i64 = int``, keeps
ordinary arbitrary-precision ``int`` semantics as it does in CPython.
"""
from __future__ import annotations

import runpy

import pytest

from pcc.frontends.python import py_parse
from pcc.frontends.python.py_lift import _Lifter, parse_and_lift
from pcc.frontends.python.structured_projection import ProjectionError, project_module_function
from pcc.frontends.python.type_infer import infer_module

RAW = ("pcc.i64", "pcc.u64")


def _function(body, name):
    for statement in body:
        kind = type(statement).__name__
        if kind == "FuncDef" and statement.name == name:
            return statement
        if kind in ("FuncDef", "ClassDef"):
            found = _function(statement.body, name)
            if found is not None:
                return found
    return None


def _types(function):
    return (
        [getattr(arg.annotation, "name", None) for arg in function.args if arg.name],
        getattr(function.return_ty, "name", None),
    )


def _signature(source, name="f"):
    function = _function(parse_and_lift(source, "provenance.py", "provenance").body, name)
    assert function is not None, name
    return _types(function)


@pytest.mark.parametrize("source", [
    "import pcc\ndef f(x: pcc.i64) -> pcc.i64:\n    return x\n",
    "import pcc.extern\ndef f(x: pcc.i64) -> pcc.i64:\n    return x\n",
    "import pcc as p\ndef f(x: p.i64) -> p.i64:\n    return x\n",
    "from pcc import i64\ndef f(x: i64) -> i64:\n    return x\n",
    "from pcc import i64 as lane\ndef f(x: lane) -> lane:\n    return x\n",
    # Unbound marker names keep their established pcc meaning.
    "def f(x: i64) -> i64:\n    return x\n",
    "def f(x: pcc.i64) -> pcc.i64:\n    return x\n",
    # A class binding is not visible from a function nested in a method.
    "class C:\n    i64 = int\n    def m(self):\n        def f(x: i64) -> i64:\n"
    "            return x\n        return f\n",
])
def test_pcc_markers_select_machine_lanes(source):
    assert _signature(source) == (["pcc.i64"], "pcc.i64")


@pytest.mark.parametrize("source", [
    "class Local:\n    i64 = int\ndef f(x: Local.i64) -> Local.i64:\n    return x * 4\n",
    "i64 = int\ndef f(x: i64) -> i64:\n    return x * 4\n",
    "import math as pcc\ndef f(x: pcc.i64) -> pcc.i64:\n    return x * 4\n",
    "import pcc\npcc = object()\ndef f(x: pcc.i64) -> pcc.i64:\n    return x * 4\n",
    "from pcc import i64\ni64 = int\ndef f(x: i64) -> i64:\n    return x * 4\n",
    "from numbers import Integral as i64\ndef f(x: i64) -> i64:\n    return x * 4\n",
    "def outer():\n    i64 = int\n    def f(x: i64) -> i64:\n        return x * 4\n    return f\n",
    "class C:\n    i64 = int\n    def f(self, x: i64) -> i64:\n        return x * 4\n",
    "def i64(x):\n    return x\ndef f(x: i64) -> i64:\n    return x * 4\n",
    "for i64 in (int,):\n    pass\ndef f(x: i64) -> i64:\n    return x * 4\n",
    "try:\n    pass\nexcept Exception as i64:\n    pass\ndef f(x: i64) -> i64:\n    return x * 4\n",
])
def test_rebound_marker_names_are_not_machine_lanes(source):
    arguments, result = _signature(source)
    assert not set(arguments + [result]) & set(RAW), (arguments, result)


@pytest.mark.parametrize("prefix", [
    "(i64 := int)",
    "global i64\n(i64 := int)",
    "if (i64 := int):\n    pass",
    "from pcc import i64\nvalue = (i64 := int)",
    "items = [(i64 := int) for _ in (0,)]",
    "text = f'{(i64 := int)}'",
    "def g(x=(i64 := int)): pass",
    "g = lambda x=(i64 := int): x",
])
def test_assignment_expression_binds_the_annotation_in_both_frontends(prefix):
    from pcc.frontends.python.pipeline_closed_world import _closed_world_shallow_lift_module

    source = prefix + "\ndef f(x: i64) -> i64:\n    return x * 4\n"
    namespace = {}
    exec(compile(source, "provenance.py", "exec", dont_inherit=True), namespace)
    assert namespace["f"].__annotations__["x"] is int
    assert namespace["f"](1 << 62) == 1 << 64
    full = parse_and_lift(source, "provenance.py", "provenance")
    shallow = _closed_world_shallow_lift_module(
        py_parse.parse(source, filename="provenance.py"), "provenance.py", "provenance",
    )
    for module in (full, shallow):
        arguments, result = _types(_function(module.body, "f"))
        assert not set(arguments + [result]) & set(RAW)


@pytest.mark.parametrize("prefix", [
    "g = lambda: (i64 := int)",
    "def g(): return (i64 := int)",
    "class C: (i64 := int)",
])
def test_inner_assignment_expression_does_not_shadow_an_outer_lane(prefix):
    source = "from pcc import i64\n" + prefix + "\ndef f(x: i64) -> i64:\n    return x\n"
    assert _signature(source) == (["pcc.i64"], "pcc.i64")


@pytest.mark.parametrize("source", [
    "def g():\n    (u64 := int)\n    def f(x: u64) -> u64: return x\n    return f\n",
    "class C:\n    (i64 := int)\n    def f(x: i64) -> i64: return x\n",
    "from pcc import i64 as lane\n(lane := int)\ndef f(x: lane) -> lane: return x\n",
    "import pcc as p\n(p := object())\ndef f(x: p.i64) -> p.i64: return x\n",
])
def test_assignment_expressions_shadow_local_and_imported_lanes(source):
    arguments, result = _signature(source)
    assert not set(arguments + [result]) & set(RAW)


def test_walrus_shadowing_keeps_python_call_and_return_abi(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = "(i64 := int)\ndef f(x: i64) -> i64:\n    return x * 4\nprint(f(1 << 62))\n"
    path = tmp_path / "precision.py"
    path.write_text(source)
    out = tmp_path / "precision.ll"
    compile_python(str(path), str(out), emit_llvm_only=True, backend="self", ir_scaffold_mode="on")
    text = out.read_text()
    assert "define external ptr @user_precision_f(ptr " in text
    assert "call i64 (i64) @user_precision_f" not in text
    with pytest.raises(ProjectionError):
        project_module_function(infer_module(parse_and_lift(source, str(path), "precision")), "f")


def test_nested_annotations_follow_the_same_binding():
    source = (
        "from typing import Optional\nclass Local:\n    i64 = int\n"
        "def f(x: Optional[Local.i64], y: list[Local.i64]) -> Local.i64 | None:\n    return x\n"
    )
    function = _function(parse_and_lift(source, "provenance.py", "provenance").body, "f")
    assert "pcc.i64" not in repr([arg.annotation for arg in function.args] + [function.return_ty])


def test_local_annotation_sees_a_rebinding_parameter():
    source = "def f(i64):\n    y: i64 = 1\n    return y\n"
    function = _function(parse_and_lift(source, "provenance.py", "provenance").body, "f")
    assert getattr(function.body[0].annotation, "name", None) not in RAW


def test_shadowed_lane_keeps_python_int_semantics(tmp_path):
    source = "class Local:\n    i64 = int\ndef f(x: Local.i64) -> Local.i64:\n    return x * 4\n"
    path = tmp_path / "shadowed_lane.py"
    path.write_text(source)
    assert runpy.run_path(str(path))["f"](1 << 62) == 1 << 64
    module = infer_module(parse_and_lift(source, "provenance.py", "provenance"))
    with pytest.raises(ProjectionError, match="only pcc.i64 qualifies|arbitrary precision"):
        project_module_function(module, "f")


def test_closed_world_signatures_match_the_full_lift():
    from pcc.frontends.python.pipeline_closed_world import _closed_world_shallow_lift_module

    source = (
        "import pcc\nclass Local:\n    i64 = int\n"
        "def shadow(x: Local.i64) -> Local.i64:\n    return x\n"
        "i64 = int\ndef bare(x: i64) -> i64:\n    return x\n"
        "def lane(x: pcc.i64) -> pcc.i64:\n    return x\n"
    )
    shallow = _closed_world_shallow_lift_module(
        py_parse.parse(source, filename="provenance.py"), "provenance.py", "provenance"
    )
    for name in ("shadow", "bare", "lane"):
        assert _signature(source, name) == _types(_function(shallow.body, name)), name
    assert _signature(source, "lane") == (["pcc.i64"], "pcc.i64")
    assert _signature(source, "shadow")[1] not in RAW
    assert _signature(source, "bare")[1] not in RAW


def test_narrow_widths_keep_their_boxed_int_projection():
    # Only the wrapping pcc.i64 and pcc.u64 lanes need the pcc package.
    source = "from pcc import gpu\ndef f(x: gpu.i32) -> gpu.i32:\n    return x\n"
    function = _function(parse_and_lift(source, "provenance.py", "provenance").body, "f")
    for ty in (function.args[0].annotation, function.return_ty):
        assert (ty.name, ty.width) == ("int", 32)


def test_a_fresh_lifter_keeps_the_unbound_marker_meaning():
    lifter = _Lifter("provenance.py")
    arg = lifter._lift_arg(("pos", "x", py_parse._Name("i64", 1), None))
    assert arg.annotation.name == "pcc.i64"
    owner = py_parse._Attr(py_parse._Name("Local", 1), "i64", 1)
    assert lifter._lift_arg(("pos", "x", owner, None)).annotation.name not in RAW
