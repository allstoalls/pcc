"""A factory can return a subclass that imports the factory's own module.

https://docs.python.org/3.15/reference/compound_stmts.html#class-definitions
"""

import pytest

from pcc.frontends.python.pipeline_closed_world import _closed_world_module_dependencies
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.pipeline_exports import (
    _read_native_exports_wire_for_module,
    _write_native_exports_wire,
)
from pcc.frontends.python.type_infer import build_unique_external_class_preload, infer_module
from pcc.frontends.python.types import PyFrontendError
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


CORE = """from typing import Optional

def make() -> Optional['Parent']:
    from . import child
    return child.Child()

class Parent:
    def name(self):
        return "parent"
"""

MAIN = """from pkg import core, other

def run():
    obj = core.make()
    print(obj.name(), isinstance(obj, core.Parent), isinstance(obj, other.Parent))
    print(type(obj).__bases__[0] is core.Parent)

run()
"""


def _write(tmp_path, base):
    package = tmp_path / "pkg"
    package.mkdir()
    sources = {
        "pkg": "",
        "pkg.core": CORE,
        "pkg.other": "class Parent: pass\n",
        "pkg.child": f"from . import {base} as provider\nclass Child(provider.Parent): pass\n",
    }
    paths = []
    for name, source in sources.items():
        path = package / (name.partition(".")[2] or "__init__")
        path = path.with_suffix(".py")
        path.write_text(source)
        paths.append(str(path))
    return paths, list(sources)


def _infer(tmp_path, mode, base):
    paths, names = _write(tmp_path, base)
    parsed, exports, derived = build_closed_world_context(paths, names)
    preload = None
    if mode == "indexed":
        wire = str(tmp_path / "exports.indexed")
        _write_native_exports_wire(
            wire, exports, derived,
            module_dependencies=dict(_closed_world_module_dependencies(parsed, names, paths, names)),
        )
        exports, derived, preload, indexed = _read_native_exports_wire_for_module(wire, "pkg.core")
        assert indexed
    own = exports["pkg.core"]
    external = {key: value for key, value in exports.items() if key != "pkg.core"}
    assert external["pkg.child"]["Child"]["base_names"] == (f"pkg.{base}.Parent",)
    if mode == "preload":
        preload = build_unique_external_class_preload(external)
    return infer_module(
        parsed[1], external_exports=external, derived_class_map=derived,
        unique_external_class_preload=preload, own_exports=own,
    )


@pytest.mark.parametrize("mode", ["memory", "preload", "indexed"])
def test_the_excluded_module_still_owns_the_base(tmp_path, mode):
    module = _infer(tmp_path, mode, "core")
    make = next(s for s in module.body if getattr(s, "name", "") == "make")
    returned = make.body[-1].value.ty
    assert (returned.module, returned.name) == ("pkg.child", "Child")
    assert [(b.module, b.name) for b in returned.bases] == [("pkg.core", "Parent")]


@pytest.mark.parametrize("mode", ["memory", "preload", "indexed"])
def test_the_same_leaf_in_a_different_module_cannot_satisfy_the_hint(tmp_path, mode):
    with pytest.raises(PyFrontendError, match="return type mismatch"):
        _infer(tmp_path, mode, "other")


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_factory_identity_and_inherited_method_match_cpython(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    _write(tmp_path, "core")
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        MAIN, "parent True False\nTrue\n", tmp_path,
        python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )
