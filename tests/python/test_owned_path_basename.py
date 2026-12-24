"""basename of pcc's path modules and the real pathlib/archive identity route.

The host runs both path modules. That does not claim execution on Windows;
closed-world IR separately checks the compiled provider route.
"""

import importlib.util
import ntpath
from pathlib import Path
import posixpath
import re

import pytest

from tests.host_stdlib_ports import load_path_module


ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = "libpy_runtime_pcc_py.a"
WINDOWS_ARCHIVE = r"D:\a\pcc\pcc\build\worker-prior-gate\runtime\libpy_runtime_pcc_py.a"
PATHS = (
    "", ".", "..", "leaf.a", "leaf.a.tmp", "/", "//", "///",
    "/root/leaf.a", "/root/leaf.a/", "root//leaf.a", "root\\leaf.a",
    "C:", "C:leaf.a", "C:\\", "C:/", "C:\\root\\leaf.a",
    "C:/root\\leaf.a", "C:\\root/leaf.a", "C:\\root\\leaf.a\\",
    "\\root\\leaf.a", "\\\\server\\share", "\\\\server\\share\\",
    "\\\\server\\share\\leaf.a", "//server/share/leaf.a",
    "\\\\?\\C:\\root\\leaf.a", "\\\\?\\UNC\\server\\share\\leaf.a",
    WINDOWS_ARCHIVE,
)


def load_provider(relative, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
@pytest.mark.parametrize("path", PATHS)
def test_basename_matches_target_lexical_oracle(oracle, path):
    module = load_path_module(oracle.__name__)
    assert module.basename(path) == oracle.basename(path)
    assert module.basename(path.encode()) == oracle.basename(path.encode())


@pytest.mark.parametrize("oracle", (posixpath, ntpath), ids=("posix", "windows"))
def test_basename_converts_a_path_object_once(oracle):
    module = load_path_module(oracle.__name__)
    events = []

    class PathValue:
        def __fspath__(self):
            events.append("fspath")
            return WINDOWS_ARCHIVE

        def __str__(self):
            raise AssertionError("unexpected stringification")

    assert module.basename(PathValue()) == oracle.basename(WINDOWS_ARCHIVE)
    assert events == ["fspath"]
    failure = LookupError("original path failure")

    class FailingPath:
        def __fspath__(self):
            raise failure

    with pytest.raises(LookupError) as caught:
        module.basename(FailingPath())
    assert caught.value is failure


@pytest.mark.parametrize("spelling", (
    ARCHIVE, "other.a", "directory/" + ARCHIVE, "directory\\" + ARCHIVE,
    ARCHIVE.upper(), ARCHIVE + ".tmp", WINDOWS_ARCHIVE, None,
))
def test_real_path_name_keeps_archive_identity_strict(monkeypatch, spelling):
    from pcc.tools import runtime_archive_provenance as provenance

    paths = load_provider("pcc/stdlib/pathlib.py", "basename_pathlib_provider")
    paths._op = load_path_module("ntpath")
    monkeypatch.setattr(provenance, "Path", paths.Path)
    manifest = dict.fromkeys(provenance._MANIFEST_FIELDS)
    manifest.update(schema=provenance.MANIFEST_SCHEMA, archive=spelling,
                    policy=provenance.PRODUCTION_POLICY,
                    target_triple="x86_64-pc-windows-msvc", member_count=1,
                    members=[{}])
    monkeypatch.setattr(provenance, "_load_json_object", lambda path: manifest)

    class ReachedMemberValidation(Exception):
        pass

    def extract(archive, *, ar):
        assert str(archive) == WINDOWS_ARCHIVE
        raise ReachedMemberValidation()

    monkeypatch.setattr(provenance, "_extract_archive_members", extract)
    assert paths.Path(WINDOWS_ARCHIVE).name == ARCHIVE
    if spelling == ARCHIVE:
        with pytest.raises(ReachedMemberValidation):
            provenance.verify_runtime_archive_manifest(
                WINDOWS_ARCHIVE, runtime_root=r"D:\a\pcc\pcc\pcc\runtime",
            )
    else:
        with pytest.raises(provenance.ProvenanceError, match="names a different archive"):
            provenance.verify_runtime_archive_manifest(
                WINDOWS_ARCHIVE, runtime_root=r"D:\a\pcc\pcc\pcc\runtime",
            )


def function_body(text, symbol):
    match = re.search(r"^define [^\n]*@" + re.escape(symbol)
                      + r"\([^\n]*\n.*?^}", text, re.M | re.S)
    assert match is not None, symbol
    return match.group()


@pytest.mark.parametrize("target,flavour", (
    ("x86_64-unknown-linux-gnu", "posixpath"), ("x86_64-pc-windows-msvc", "ntpath"),
))
def test_path_name_uses_the_compiled_path_module(tmp_path, target, flavour):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.type_infer import infer_module
    from tests.owned_ir_validation import verify_ir_text

    paths = [str(ROOT / "pcc/stdlib" / name) for name in ("pathlib.py", flavour + ".py", "os.py", "sys.py")]
    names = ["pathlib", flavour, "os", "sys"]
    modules, exports, derived = build_closed_world_context(paths, names)
    emitted = {}
    for index in (0, 1):
        name = names[index]
        external = {key: value for key, value in exports.items() if key != name}
        module = infer_module(modules[index], external_exports=external, derived_class_map=derived)
        generator = L1CodeGen(module, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
        generator._target_triple = target
        generator._prefer_native_callable_values = True
        generator._skip_program_main = True
        generator._sibling_module_inits = names
        generator._native_module_exports = external
        text = str(generator.generate())
        (tmp_path / (name + ".ll")).write_text(text)
        verify_ir_text(text)
        emitted[name] = text
    name_body = function_body(emitted["pathlib"], "user_pathlib_PurePath_name")
    assert "@py_compiled_module_import_by_name(" in emitted["pathlib"]
    assert re.search(r"call[^\n]*@py_(?:obj_load_method|obj_getattr|module_attr_get(?:_site)?)\(", name_body)
    assert re.search(r"call[^\n]*@py_obj_call_(?:slots|value_roots|vector_borrowed_roots|loaded_method_owned_roots)\(", name_body)
    assert "@py_os_path_basename(" not in name_body
    basename = function_body(emitted[flavour], "user_" + flavour + "_basename")
    for body in (name_body, basename):
        assert not re.search(r"call[^\n]*@py_cpy_", body)
        assert "strict.nolib.stub" not in body
