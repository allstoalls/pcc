"""A computed bool/float module global imported by a sibling module.

Python Language Reference, "The import statement"
(https://docs.python.org/3.15/reference/simple_stmts.html#import): ``from
provider import NAME`` binds the value of ``provider.NAME``. The closed-world
export table publishes a computed top-level binding
(``FLAG = sys.implementation.name == "cpython"``) as an object
``module_global``, and importers load ``.modvar.provider.FLAG`` as a
``PyObject*``. Inference in the provider typed the same binding as an unboxed
bool or float, so the importer read one byte (or a double) plus its
neighbours as a pointer and took a reference on it. Native Stage1 hit this in
``self_backend_aarch64_typed_cfg`` importing ``_HOST_READSPAN_SCALAR``; the
Mac smoke's refcount provenance probe reported "refcount operation on an
unmanaged pointer" (RC97).

The provider's inference now receives its own export entry and keeps such a
binding in an object slot. Ints keep their inferred type: ``box_int_abi``
already negotiates their slot.
"""
from __future__ import annotations

import os
import subprocess
import sys

from pcc.frontends.python.export_meta import decode_type
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.py_ast import (
    Assign,
    DynType,
    IntType,
    Name,
    TupleExpr,
)
from pcc.frontends.python.type_infer import infer_module


_PROVIDER = """\
import math
import sys

IS_CPYTHON = sys.implementation.name == "cpython"
NOT_CPYTHON = sys.implementation.name != "cpython"
HAS_ARGV = len(sys.argv) >= 1
RATIO = math.sqrt(2.25)
HALF = len("abcde") / 2
COUNT = len("abcde") * 2
ROOT, ODD = math.sqrt(9.0), len("abc") % 2 == 1


def describe() -> str:
    parts = []
    if IS_CPYTHON == NOT_CPYTHON:
        parts.append("same")
    if HAS_ARGV:
        parts.append("argv")
    parts.append(str(RATIO + HALF))
    parts.append(str(COUNT + 1))
    return ",".join(parts)
"""

_MAIN = """\
import sys
import provider
from provider import IS_CPYTHON, NOT_CPYTHON, HAS_ARGV, RATIO, HALF, COUNT, describe
from provider import ROOT, ODD


def use() -> str:
    left = "yes" if HAS_ARGV else "no"
    return left + str(RATIO * 2.0) + str(HALF + 0.5) + str(COUNT)


print(IS_CPYTHON == (sys.implementation.name == "cpython"), NOT_CPYTHON != IS_CPYTHON)
print(HAS_ARGV, RATIO, HALF, COUNT)
print(use())
print(describe())
print(provider.RATIO + provider.HALF, provider.HAS_ARGV)
print(ROOT, ODD)
"""

_COMPUTED_SCALARS = ("IS_CPYTHON", "NOT_CPYTHON", "HAS_ARGV", "RATIO", "HALF")
_UNPACKED_SCALARS = ("ROOT", "ODD")


def _top_level_binding_types(typed_module) -> dict:
    types = {}
    for stmt in typed_module.body:
        if isinstance(stmt, Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if isinstance(target, Name):
                types[target.ident] = target.ty
            elif isinstance(target, TupleExpr):
                for elem in target.elems:
                    if isinstance(elem, Name):
                        types[elem.ident] = elem.ty
    return types


def _closed_world_provider(tmp_path):
    provider = tmp_path / "provider.py"
    provider.write_text(_PROVIDER, encoding="utf-8")
    parsed, exports, _derived = build_closed_world_context(
        [str(provider)], ["provider"], profile=None,
    )
    return parsed[0], exports["provider"]


def test_export_table_publishes_computed_scalars_as_objects(tmp_path):
    _parsed, own = _closed_world_provider(tmp_path)
    for name in _COMPUTED_SCALARS + _UNPACKED_SCALARS + ("COUNT",):
        info = own[name]
        assert info["kind"] == "module_global", name
        assert isinstance(decode_type(info["value_ty"]), DynType), name


def test_provider_inference_keeps_published_object_slot(tmp_path):
    parsed, own = _closed_world_provider(tmp_path)
    unpublished = _top_level_binding_types(infer_module(parsed))
    published = _top_level_binding_types(infer_module(parsed, own_exports=own))
    for name in _COMPUTED_SCALARS + _UNPACKED_SCALARS:
        # Without its own entry, inference picks an unboxed bool/float slot.
        # Comparing a dynamic attribute has a dynamic result either way.
        if name not in ("IS_CPYTHON", "NOT_CPYTHON"):
            assert not isinstance(unpublished[name], DynType), name
        assert isinstance(published[name], DynType), name
    assert isinstance(published["COUNT"], IntType)


def test_annotated_binding_keeps_its_declared_type(tmp_path):
    provider = tmp_path / "provider.py"
    provider.write_text(
        "import sys\nFLAG: bool = sys.implementation.name == 'cpython'\n",
        encoding="utf-8",
    )
    parsed, exports, _derived = build_closed_world_context(
        [str(provider)], ["provider"], profile=None,
    )
    typed = infer_module(parsed[0], own_exports=exports["provider"])
    assert not isinstance(_top_level_binding_types(typed)["FLAG"], DynType)


def test_imported_computed_scalars_execute_natively(tmp_path):
    (tmp_path / "provider.py").write_text(_PROVIDER, encoding="utf-8")
    main = tmp_path / "main.py"
    main.write_text(_MAIN, encoding="utf-8")
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    reference = subprocess.run(
        [sys.executable, str(main)],
        cwd=tmp_path, text=True, capture_output=True, timeout=60, env=env,
    )
    assert reference.returncode == 0, reference.stderr
    exe = tmp_path / "main"
    build = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", str(main), "-o", str(exe)],
        text=True, capture_output=True, timeout=600, env=env,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    # Mode 2 reports a reference operation on an unmanaged pointer without
    # aborting, so the whole program's output is still compared.
    env["PCC_GC_REFCOUNT_PROVENANCE_PROBE"] = "2"
    run = subprocess.run(
        [str(exe)], cwd=tmp_path, text=True, capture_output=True, timeout=60, env=env,
    )
    assert run.returncode == 0, run.stderr
    assert "unmanaged pointer" not in run.stderr, run.stderr
    assert run.stdout == reference.stdout
