"""Host-only freshness contracts for relocated compiled module origins."""

import hashlib
import io
import ntpath
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from pcc.backend import self_backend_cache_identity as backend_identity
from pcc.driver import bootstrap_cache_identity as bootstrap_identity
from pcc.driver import source_closure
from pcc.tools import runtime_archive_provenance as provenance


_IMPORTS = {
    # The two steps of a runtime build and the Makefile's object writer.
    "pcc/frontends/python/owned_runtime_build.py": "from pcc.frontends.python import runtime_object_step\n",
    "pcc/frontends/python/runtime_object_step.py": "def emit():\n    from pcc.backend import owned_object_emit\n",
    "pcc/ir/optimization/driver.py": "",
    # The Makefile's rules run the command line: its own text and what it
    # loads at start count, its other commands do not.
    "pcc/__main__.py": "from pcc.driver.cli_bootstrap import main\n",
    "pcc/driver/cli_bootstrap.py": "from pcc.driver import cli_contract\ndef gui():\n    from pcc.driver import cli_gui\n",
    "pcc/driver/cli_contract.py": "",
    "pcc/tools/ir_to_obj.py": "from ..backend.owned_object_emit import emit_owned_object\n",
    "pcc/backend/owned_object_emit.py": "import os\nfrom pcc.backend.arm64_asm_driver import assemble\n",
    "pcc/backend/arm64_asm_driver.py": "",
}
_CLOSURE = ("pcc/__init__.py", "pcc/frontends/python/pipeline.py", *_IMPORTS)
_OUTSIDE = (
    "pcc/stdlib/__init__.py", "pcc/backend/self_backend_dispatch.py", "pcc/backend/macho_exec.py", "pcc/driver/cli_gui.py",
    "pcc/backend/self_backend_cache_identity.py", "pcc/driver/bootstrap_cache_identity.py",
    "pcc/tools/runtime_archive_provenance.py", "scripts/bootstrap.py",
)
_MAKEFILE = "pcc/runtime/Makefile"


def _source(root, *, frontend="frontend = 1\n"):
    for relative in (*_CLOSURE, *_OUTSIDE, _MAKEFILE):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# synthetic identity input: " + relative + "\n" + _IMPORTS.get(relative, ""))
    (root / "pcc/frontends/python/pipeline.py").write_text(frontend)
    return root


def _expected(root, read=Path.read_bytes):
    """The identity of the synthetic tree, from its known closure."""
    digest = hashlib.sha256()
    for relative in (*sorted(_CLOSURE), _MAKEFILE):
        name = relative.encode("utf-8")
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(hashlib.sha256(read(root / relative)).hexdigest().encode("ascii"))
    return digest.hexdigest()


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.delenv("PCC_SOURCE_ROOT", raising=False)
    monkeypatch.delenv("PCC_REPO_ROOT", raising=False)
    monkeypatch.setattr(provenance, "_CODEGEN_CHECKSUM_CACHE", {})
    return _source(tmp_path / "source")


def _origins(monkeypatch, root):
    for module, relative in (
        (provenance, "pcc/tools/runtime_archive_provenance.py"),
        (bootstrap_identity, "pcc/driver/bootstrap_cache_identity.py"),
        (backend_identity, "pcc/backend/self_backend_cache_identity.py"),
    ):
        monkeypatch.setattr(module, "__file__", str(root / relative))


@pytest.mark.parametrize("selection", ["source-repo", "source-package", "repo", "both"])
def test_explicit_root_relocates_all_codegen_hash_inputs(source, tmp_path, monkeypatch, selection):
    expected = _expected(source)
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    if selection.startswith("source") or selection == "both":
        monkeypatch.setenv("PCC_SOURCE_ROOT", str(source / "pcc" if selection == "source-package" else source))
    if selection in ("repo", "both"):
        monkeypatch.setenv("PCC_REPO_ROOT", str(source))
    assert provenance.codegen_checksum() == expected
    assert not provenance.manifest_is_stale_for_current_codegen({"members": [{"codegen_checksum": expected}]})
    for invalid in ("unknown", "f" * 64, ""):
        assert provenance.manifest_is_stale_for_current_codegen({"members": [{"codegen_checksum": invalid}]})


def test_no_override_preserves_module_source_identity(source, monkeypatch):
    expected = _expected(source)
    _origins(monkeypatch, source)
    assert provenance.codegen_checksum() == expected


@pytest.mark.parametrize("selection", ["source", "repo", "conflict", "incomplete", "file"])
def test_invalid_explicit_root_cannot_reuse_warm_cache(source, tmp_path, monkeypatch, selection):
    _origins(monkeypatch, source)
    expected = provenance.codegen_checksum()
    assert expected == _expected(source)
    other = tmp_path / "other"
    if selection == "conflict":
        _source(other)
        monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
        monkeypatch.setenv("PCC_REPO_ROOT", str(other))
    else:
        if selection == "incomplete":
            (other / "pcc").mkdir(parents=True)
            (other / "pcc/__init__.py").write_text("")
        elif selection == "file":
            other.write_text("not a source directory\n")
        monkeypatch.setenv("PCC_REPO_ROOT" if selection == "repo" else "PCC_SOURCE_ROOT", str(other))
    assert provenance.codegen_checksum() == "unknown"
    assert provenance.manifest_is_stale_for_current_codegen({"members": [{"codegen_checksum": expected}]})


def test_cache_is_bound_to_selected_source_root(source, tmp_path, monkeypatch):
    other = _source(tmp_path / "other", frontend="frontend = 2\n")
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    first = provenance.codegen_checksum()
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(other))
    second = provenance.codegen_checksum()
    assert first == _expected(source)
    assert second == _expected(other)
    assert first != second
    assert provenance.manifest_is_stale_for_current_codegen({"members": [{"codegen_checksum": first}]})


@pytest.mark.parametrize("relative", [
    "pcc/tools/ir_to_obj.py", "pcc/backend/owned_object_emit.py",
    "pcc/frontends/python/runtime_object_step.py", _MAKEFILE,
])
def test_missing_emitter_input_remains_unknown(source, tmp_path, monkeypatch, relative):
    expected = _expected(source)
    (source / relative).unlink()
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    assert provenance.codegen_checksum() == "unknown"
    assert provenance.manifest_is_stale_for_current_codegen({"members": [{"codegen_checksum": expected}]})


@pytest.mark.parametrize("relative,relevant", [
    *((relative, True) for relative in (*_CLOSURE, _MAKEFILE)),
    *((relative, False) for relative in _OUTSIDE),
])
def test_only_reachable_sources_change_the_identity(source, monkeypatch, relative, relevant):
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    before = provenance.codegen_checksum()
    with open(source / relative, "a") as stream:
        stream.write("# edited\n")
    monkeypatch.setattr(provenance, "_CODEGEN_CHECKSUM_CACHE", {})
    assert (provenance.codegen_checksum() != before) == relevant
    assert provenance.codegen_checksum() == provenance.codegen_checksum_for_root(source)


def test_package_and_repository_overrides_may_name_same_source(source, tmp_path, monkeypatch):
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source / "pcc"))
    monkeypatch.setenv("PCC_REPO_ROOT", str(source))
    assert provenance.codegen_checksum() == _expected(source)


def test_missing_origin_without_override_remains_unknown(source, tmp_path, monkeypatch):
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    assert provenance.codegen_checksum() == "unknown"
    assert provenance.manifest_is_stale_for_current_codegen({"members": [{"codegen_checksum": _expected(source)}]})


def test_identical_source_at_another_root_preserves_digest(source, tmp_path, monkeypatch):
    other = _source(tmp_path / "other")
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    first = provenance.codegen_checksum()
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(other))
    assert provenance.codegen_checksum() == first == _expected(other)


def test_unknown_identity_does_not_poison_repaired_source(source, monkeypatch):
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    path = source / "pcc/tools/ir_to_obj.py"
    original = path.read_bytes()
    path.unlink()
    assert provenance.codegen_checksum() == "unknown"
    path.write_bytes(original)
    assert provenance.codegen_checksum() == _expected(source)


@pytest.mark.parametrize("selection", ["source", "source-package", "repo", "repo-package", "both"])
def test_selected_native_path_provider_hashes_relocated_source(source, tmp_path, monkeypatch, selection):
    from pcc.stdlib.pathlib import Path as NativePath

    expected = _expected(source)
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    for module in (provenance, bootstrap_identity, backend_identity):
        monkeypatch.setattr(module, "Path", NativePath)
    if selection.startswith("source") or selection == "both":
        monkeypatch.setenv("PCC_SOURCE_ROOT", str(source / "pcc" if selection == "source-package" else source))
    if selection.startswith("repo") or selection == "both":
        monkeypatch.setenv("PCC_REPO_ROOT", str(source / "pcc" if selection == "repo-package" else source))
    assert provenance.codegen_checksum() == expected


@pytest.mark.parametrize("provider", ["host", "pcc"])
@pytest.mark.parametrize("selection", ["source-alias", "package-alias", "repo-alias"])
def test_symlink_aliases_select_one_codegen_root(source, tmp_path, monkeypatch, provider, selection):
    from pcc.stdlib.pathlib import Path as NativePath

    expected = _expected(source)
    alias = tmp_path / "source-alias"
    alias.symlink_to(source, target_is_directory=True)
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    if provider == "pcc":
        # Interpret the actual selected Path provider; this is not native
        # execution. Its POSIX resolve() only performs lexical normalization.
        for module in (provenance, bootstrap_identity, backend_identity):
            monkeypatch.setattr(module, "Path", NativePath)
    if selection == "repo-alias":
        monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
        monkeypatch.setenv("PCC_REPO_ROOT", str(alias))
    else:
        monkeypatch.setenv("PCC_SOURCE_ROOT", str(alias / "pcc" if selection == "package-alias" else alias))
        monkeypatch.setenv("PCC_REPO_ROOT", str(source))
    assert provenance.codegen_checksum() == expected
    assert provenance._CODEGEN_CHECKSUM_CACHE["root"] == str(source)
    assert not provenance.manifest_is_stale_for_current_codegen({"members": [{"codegen_checksum": expected}]})


def test_literal_tilde_matches_runtime_source_path_interpretation(source, tmp_path, monkeypatch):
    literal = _source(tmp_path / "~" / "source")
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "different-home"))
    monkeypatch.setenv("PCC_SOURCE_ROOT", "~/source")
    assert provenance.codegen_checksum() == _expected(literal)


def test_lexical_parent_is_normalized_before_path_resolution(source, tmp_path, monkeypatch):
    expected = _expected(source)
    _origins(monkeypatch, tmp_path / "missing-compiled-origin")
    raw = str(tmp_path / "link" / ".." / "source")
    original_path = provenance.Path
    seen = []

    def normalized_path(value):
        seen.append(str(value))
        assert str(value) != raw, "discovery normalizes lexical parents before resolving"
        return original_path(value)

    monkeypatch.setattr(provenance, "Path", normalized_path)
    monkeypatch.setenv("PCC_SOURCE_ROOT", raw)
    assert provenance.codegen_checksum() == expected
    assert str(source) in seen


@pytest.mark.parametrize("selection", ("origin", "source", "source-package", "repo-package"))
@pytest.mark.parametrize("crlf", (False, True), ids=("lf", "crlf"))
def test_windows_owned_providers_compute_current_checksum(source, monkeypatch, selection, crlf):
    """Keep real os/pathlib provider bodies; model only Windows ABI and I/O.

    This host check covers discovery, inventory and bytes. It is not native
    execution. The old dirname body failed before hashing with parents=['.'].
    """
    from tests.host_stdlib_ports import load_path_module
    from tests.python.test_owned_path_basename import load_provider

    windows_root = r"D:\a\pcc\pcc"
    # pcc's own ntpath, whose questions to the file system are answered below.
    windows_path = load_path_module("ntpath")
    windows_os = SimpleNamespace(path=windows_path, sep="\\", environ={}, fspath=os.fspath)

    def mapped(value):
        relative = ntpath.relpath(str(value), windows_root)
        if relative == ".." or relative.startswith("..\\"):
            raise OSError("outside modeled checkout")
        return source / relative.replace("\\", "/")

    def source_bytes(path):
        data = path.read_bytes()
        return data.replace(b"\n", b"\r\n") if crlf else data

    # Names in the identity are the same on every platform; bytes are not
    # normalized, so a CRLF checkout is another tree.
    expected = _expected(source, source_bytes)

    windows_path.abspath = ntpath.normpath
    windows_path.realpath = ntpath.normpath
    windows_path.exists = lambda value: mapped(value).exists()
    windows_path.isfile = lambda value: mapped(value).is_file()
    windows_path.isdir = lambda value: mapped(value).is_dir()
    windows_os.listdir = lambda value: [path.name for path in mapped(value).iterdir()]
    windows_os.stat = lambda value: mapped(value).stat()
    paths = load_provider("pcc/stdlib/pathlib.py", "checksum_windows_pathlib")
    paths.os = windows_os
    paths._op = windows_os.path

    def read_windows(value, mode="r"):
        assert mode == "rb"
        return io.BytesIO(source_bytes(mapped(value)))

    # The provider spells the builtin ``builtins.open`` because ``Path``
    # defines ``open``; model the Windows read there.
    paths.builtins = SimpleNamespace(open=read_windows)
    for module, relative in (
        (provenance, r"pcc\tools\runtime_archive_provenance.py"),
        (bootstrap_identity, r"pcc\driver\bootstrap_cache_identity.py"),
        (backend_identity, r"pcc\backend\self_backend_cache_identity.py"),
    ):
        monkeypatch.setattr(module, "Path", paths.Path)
        monkeypatch.setattr(module, "__file__", windows_root + "\\" + relative)
    monkeypatch.setattr(provenance, "os", windows_os)
    monkeypatch.setattr(bootstrap_identity, "os", windows_os)
    monkeypatch.setattr(source_closure, "os", windows_os)
    monkeypatch.setattr(source_closure, "open", read_windows, raising=False)
    if selection.startswith("source"):
        windows_os.environ["PCC_SOURCE_ROOT"] = windows_root + (r"\pcc" if selection.endswith("package") else "")
    elif selection == "repo-package":
        windows_os.environ["PCC_REPO_ROOT"] = windows_root + r"\pcc"

    assert str(provenance._codegen_source_root()) == windows_root
    assert provenance.codegen_checksum() == expected
    manifest = {"members": [{"codegen_checksum": expected}]}
    assert not provenance.manifest_is_stale_for_current_codegen(manifest)
    assert provenance.manifest_is_stale_for_current_codegen(
        {"members": [{"codegen_checksum": "f" * 64}]}
    )
    # Root validation must precede the warm cache, including on Windows.
    marker = source / "pcc/frontends/python/pipeline.py"
    marker.unlink()
    assert provenance.codegen_checksum() == "unknown"
    assert provenance.manifest_is_stale_for_current_codegen(manifest)


@pytest.fixture
def recorded(source, monkeypatch):
    """A tree whose identity is recorded; counts the scans that follow."""
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    monkeypatch.setattr(bootstrap_identity, "_SETTLED_NS", -(10 ** 12))
    (source / "pcc/runtime/build_owned").mkdir()
    scans = []
    scan = bootstrap_identity.runtime_compiler_files
    monkeypatch.setattr(bootstrap_identity, "runtime_compiler_files",
                        lambda *args: scans.append(args) or scan(*args))

    def identity():
        provenance._CODEGEN_CHECKSUM_CACHE.clear()
        before = len(scans)
        return provenance.codegen_checksum(), len(scans) - before

    assert identity() == (_expected(source), 1)
    assert identity() == (_expected(source), 0)
    return identity


def test_recorded_identity_follows_every_source(source, recorded):
    for relative in (*_CLOSURE, _MAKEFILE):
        path = source / relative
        state = path.stat()
        # Same size and write time: the change time still tells.
        path.write_bytes(path.read_bytes().replace(b"synthetic", b"Synthetic").replace(b"frontend = 1", b"frontend = 2"))
        os.utime(path, ns=(state.st_atime_ns, state.st_mtime_ns))
        assert path.stat().st_size == state.st_size
        assert recorded() == (_expected(source), 1), relative
        assert recorded() == (_expected(source), 0), relative


def test_recorded_identity_follows_new_and_removed_modules(source, recorded):
    before = recorded()[0]
    # A package now answers an import that a module answered.
    package = source / "pcc/backend/arm64_asm_driver"
    package.mkdir()
    (package / "__init__.py").write_text("changed = 1\n")
    changed, scans = recorded()
    assert changed != before and scans == 1
    (package / "__init__.py").unlink()
    package.rmdir()
    assert recorded() == (before, 1)
    (source / "pcc/backend/arm64_asm_driver.py").unlink()
    (source / "pcc/tools/ir_to_obj.py").unlink()
    assert recorded()[0] == "unknown"


def test_unusable_identity_records_are_computed_again(source, recorded, monkeypatch):
    record, = (source / "pcc/runtime/build_owned").iterdir()
    text = record.read_text()
    lines = text.split("\n")
    for broken in ("", "end", text[:-3], "\n".join([lines[0], "f" * 63, *lines[2:]]),
                   "\n".join(["other", *lines[1:]]), text.replace("\t", " "),
                   "\n".join([*lines[:-1], "x\t1\tpcc", "end"])):
        record.write_text(broken)
        assert recorded() == (_expected(source), 1)
        assert record.read_text() == text
    # Another compiler asks: its scan may answer differently.
    monkeypatch.setattr(bootstrap_identity, "_IDENTITY_RECORD_SCHEMA", "next")
    assert recorded() == (_expected(source), 1)


def test_fresh_sources_and_installed_trees_leave_no_record(source, monkeypatch):
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    assert provenance.codegen_checksum() == _expected(source)
    directory = source / "pcc/runtime/build_owned"
    assert not directory.exists()
    directory.mkdir()
    provenance._CODEGEN_CHECKSUM_CACHE.clear()
    # The sources were written just now: an equal timestamp could hide an edit.
    assert provenance.codegen_checksum() == _expected(source)
    assert not list(directory.iterdir())


def test_an_installed_tree_keeps_its_record_in_the_users_cache(source, monkeypatch, tmp_path):
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(source))
    monkeypatch.setattr(bootstrap_identity, "_SETTLED_NS", -(10 ** 12))
    cache = tmp_path / "user" / "module-objects"
    scan = bootstrap_identity.runtime_compiler_files
    scans = []
    monkeypatch.setattr(bootstrap_identity, "runtime_compiler_files",
                        lambda *args: scans.append(args) or scan(*args))
    for expected_scans in (1, 1):
        provenance._CODEGEN_CHECKSUM_CACHE.clear()
        assert provenance.codegen_checksum(str(cache)) == _expected(source)
        assert len(scans) == expected_scans
    record, = cache.iterdir()
    # Another installation has a record of its own.
    other = tmp_path / "other"
    shutil.copytree(source, other)
    monkeypatch.setenv("PCC_SOURCE_ROOT", str(other))
    (other / _MAKEFILE).write_text("other\n")
    assert provenance.codegen_checksum(str(cache)) == _expected(other) != _expected(source)
    assert record in cache.iterdir() and len(list(cache.iterdir())) == 2
    assert not (source / "pcc/runtime/build_owned").exists()
