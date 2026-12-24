"""Ordinary dirname owns closed-world pathlib source-root discovery.

The host runs both of pcc's path modules. These are host checks, not native
Windows execution or bootstrap qualification.
"""

import ntpath
from pathlib import Path
import posixpath
import re

import pytest

from tests.python.test_owned_path_basename import (
    PATHS,
    function_body,
    load_provider,
)
from tests.host_stdlib_ports import load_path_module


ROOT = Path(__file__).resolve().parents[2]
WINDOWS_ORIGIN = r"D:\a\pcc\pcc\pcc\tools\runtime_archive_provenance.py"


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
@pytest.mark.parametrize("path", PATHS + (WINDOWS_ORIGIN,))
def test_dirname_matches_target_lexical_oracle(oracle, path):
    module = load_path_module(oracle.__name__)
    assert module.dirname(path) == oracle.dirname(path)
    assert module.dirname(path.encode()) == oracle.dirname(path.encode())


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
def test_dirname_converts_a_path_object_once(oracle):
    module = load_path_module(oracle.__name__)
    events = []

    class PathValue:
        def __fspath__(self):
            events.append("fspath")
            return WINDOWS_ORIGIN

        def __str__(self):
            raise AssertionError("unexpected stringification")

    assert module.dirname(PathValue()) == oracle.dirname(WINDOWS_ORIGIN)
    assert events == ["fspath"]
    failure = LookupError("original path failure")

    class FailingPath:
        def __fspath__(self):
            raise failure

    with pytest.raises(LookupError) as caught:
        module.dirname(FailingPath())
    assert caught.value is failure


def test_real_path_parents_preserve_windows_source_root():
    paths = load_provider("pcc/stdlib/pathlib.py", "dirname_pathlib_provider")
    paths._op = load_path_module("ntpath")
    origin = paths.Path(WINDOWS_ORIGIN)
    assert str(origin.parent) == ntpath.dirname(WINDOWS_ORIGIN)
    assert [str(parent) for parent in origin.parents] == [
        r"D:\a\pcc\pcc\pcc\tools", r"D:\a\pcc\pcc\pcc",
        r"D:\a\pcc\pcc", r"D:\a\pcc", r"D:\a", "D:\\",
    ]
    assert all(isinstance(parent, paths.Path) for parent in origin.parents)


@pytest.mark.parametrize("target,flavour", (
    ("x86_64-unknown-linux-gnu", "posixpath"), ("x86_64-pc-windows-msvc", "ntpath"),
))
def test_path_parents_use_the_compiled_path_module(tmp_path, target, flavour):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.type_infer import infer_module
    from tests.owned_ir_validation import verify_ir_text

    paths = [str(ROOT / "pcc/stdlib" / name)
             for name in ("pathlib.py", flavour + ".py", "os.py", "sys.py")]
    names = ["pathlib", flavour, "os", "sys"]
    modules, exports, derived = build_closed_world_context(paths, names)
    emitted = {}
    for index in (0, 1):
        name = names[index]
        external = {key: value for key, value in exports.items() if key != name}
        module = infer_module(modules[index], external_exports=external,
                              derived_class_map=derived)
        generator = L1CodeGen(module, emit_cpy_main_exitcode=False,
                             ir_scaffold_mode="on")
        generator._module_source_path = paths[index]
        generator._target_triple = target
        generator._prefer_native_callable_values = True
        generator._skip_program_main = True
        generator._sibling_module_inits = names
        generator._native_module_exports = external
        text = str(generator.generate())
        (tmp_path / (name + ".ll")).write_text(text)
        verify_ir_text(text)
        emitted[name] = text
    dirname = function_body(emitted[flavour], "user_" + flavour + "_dirname")
    assert "@py_compiled_module_import_by_name(" in emitted["pathlib"]
    bodies = [dirname]
    for method in ("parent", "_parent_raw_paths"):
        body = function_body(emitted["pathlib"], "user_pathlib_PurePath_" + method)
        assert re.search(r"call[^\n]*@py_(?:obj_getattr|module_attr_get(?:_site)?)\(", body)
        assert re.search(r"call[^\n]*@py_obj_call_(?:slots|value_roots|vector_borrowed_roots|loaded_method_owned_roots)\(", body)
        assert "@py_os_path_dirname(" not in body
        bodies.append(body)
    for body in bodies:
        assert not re.search(r"call[^\n]*@py_cpy_", body)
        assert "strict.nolib.stub" not in body
