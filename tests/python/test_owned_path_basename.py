"""basename of pcc's path modules and the archive's identity by its name.

The host runs both path modules. That does not claim execution on Windows;
closed-world IR separately checks the compiled provider route.
"""

import ntpath
from pathlib import Path, PureWindowsPath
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


class WindowsPath(PureWindowsPath):
    """What pathlib.Path is on Windows, for code that only resolves paths."""

    def resolve(self, strict=False):
        return self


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

    monkeypatch.setattr(provenance, "Path", WindowsPath)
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
    assert WindowsPath(WINDOWS_ARCHIVE).name == ARCHIVE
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


def path_function_body(tmp_path, target, flavour, function):
    """The IR of one function of a path module compiled in a closed world."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.type_infer import infer_module
    from tests.owned_ir_validation import verify_ir_text

    names = [flavour, "os", "sys"]
    paths = [str(ROOT / "pcc/stdlib" / (name + ".py")) for name in names]
    modules, exports, derived = build_closed_world_context(paths, names)
    external = {key: value for key, value in exports.items() if key != flavour}
    module = infer_module(modules[0], external_exports=external, derived_class_map=derived)
    generator = L1CodeGen(module, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    generator._module_source_path = paths[0]
    generator._target_triple = target
    generator._prefer_native_callable_values = True
    generator._skip_program_main = True
    generator._sibling_module_inits = names
    generator._native_module_exports = external
    text = str(generator.generate())
    (tmp_path / (flavour + ".ll")).write_text(text)
    verify_ir_text(text)
    return function_body(text, "user_" + flavour + "_" + function)


@pytest.mark.parametrize("function", ("basename", "dirname"))
@pytest.mark.parametrize("target,flavour", (
    ("x86_64-unknown-linux-gnu", "posixpath"), ("x86_64-pc-windows-msvc", "ntpath"),
))
def test_path_functions_compile_without_cpython(tmp_path, target, flavour, function):
    body = path_function_body(tmp_path, target, flavour, function)
    assert not re.search(r"call[^\n]*@py_cpy_", body)
    assert "strict.nolib.stub" not in body
