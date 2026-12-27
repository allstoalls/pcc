"""``pcc1 app.py`` run mode must not hash every byte of every source.

The run-mode cache key used to read and FNV-hash the full content of every
``.py`` file under every inferred package-site root.  For one ordinary root set
(13302 files, 236 MB) that cost 29.3 s on CPython, and pcc1's compiled byte
loop turned ``pcc1 app.py`` into an apparent hang: 2463 of 2487 samples sat in
``_python_run_cache_key``.  A run cache only has to notice that a source
changed. Both commands use one identity per source, including the file
number and nanosecond timestamps. Cost should scale with file count,
and even a replacement with the old size and write time must invalidate.
"""

from __future__ import annotations

import builtins
import os
import time
from pathlib import Path

import pytest

from pcc.driver import cli_bootstrap, cli_core, cli_shared_paths

_KEY_ARGS = {
    "python_library": False,
    "ir_scaffold": "on",
    "backend": "self",
}


def _tree(root: Path, files: int, bytes_each: int) -> Path:
    package = root / "wide_pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    body = "# " + ("x" * bytes_each) + "\n"
    for index in range(files):
        (package / f"mod_{index}.py").write_text(body, encoding="utf-8")
    entry = root / "app.py"
    entry.write_text("print('hi')\n", encoding="utf-8")
    return entry


def _key(entry: Path) -> str:
    return cli_bootstrap._python_run_cache_key(str(entry), **_KEY_ARGS)


@pytest.fixture(params=["pcc0", "pcc1"])
def key(request):
    if request.param == "pcc1":
        return _key
    return lambda entry: cli_core._python_run_cache_key(str(entry), gpu_backend=None, **_KEY_ARGS)


def test_the_key_does_not_read_file_contents(tmp_path, monkeypatch, key):
    entry = _tree(tmp_path, 8, 64)
    package = tmp_path / "wide_pkg"
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(package))
    opened = []
    stamped = []
    original_open = builtins.open
    original_identity = cli_shared_paths._run_file_identity

    def observe_open(path, *args, **kwargs):
        opened.append(path)
        return original_open(path, *args, **kwargs)

    def observe_stamp(path):
        stamped.append(path)
        return original_identity(path)

    monkeypatch.setattr(builtins, "open", observe_open)
    monkeypatch.setattr(cli_shared_paths, "_run_file_identity", observe_stamp)
    assert key(entry)
    for path in (entry, *package.glob("*.py")):
        assert str(path) not in opened and path not in opened
        assert stamped.count(str(path)) == 1


@pytest.mark.parametrize("where", ["entry", "import", "runtime"])
def test_replacement_with_preserved_size_and_mtime_changes_key(tmp_path, monkeypatch, key, where):
    entry = _tree(tmp_path, 2, 64)
    archive = tmp_path / "libpcc.a"
    archive.write_bytes(b"fixture")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(archive))
    target = {"entry": entry, "import": tmp_path / "wide_pkg/mod_0.py", "runtime": archive}[where]
    before = key(entry)
    stamp = target.stat()
    swap = tmp_path / "replacement"
    swap.write_bytes(b"z" * stamp.st_size)
    os.utime(swap, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    swap.replace(target)
    assert target.stat().st_mtime_ns == stamp.st_mtime_ns
    assert key(entry) != before


@pytest.mark.parametrize("package", ["build", "dist", "venv", "__pycache__"])
@pytest.mark.parametrize("regular", [True, False])
def test_source_identity_includes_packages_named_like_output_dirs(tmp_path, monkeypatch, key, package, regular):
    monkeypatch.delenv("PCC_PACKAGE_SITE", raising=False)
    entry = tmp_path / "main.py"
    entry.write_text(f"from {package} import settings\nprint(settings.answer)\n")
    directory = tmp_path / package
    directory.mkdir()
    if regular:
        (directory / "__init__.py").write_text("")
    dep = directory / "settings.py"
    missing = key(entry)
    dep.write_text("answer = 41\n")
    present = key(entry)
    assert missing != present
    previous = dep.stat()
    new = tmp_path / "changed"
    new.write_text("answer = 42\n")
    os.utime(new, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    new.replace(dep)
    changed = key(entry)
    assert changed != present and changed == key(entry)
    dep.unlink()
    assert key(entry) == missing


def test_hidden_tool_directory_needs_an_explicit_import_root(tmp_path, monkeypatch, key):
    monkeypatch.delenv("PCC_PACKAGE_SITE", raising=False)
    entry = tmp_path / "main.py"
    entry.write_text("import settings\n")
    previous = key(entry)
    site = tmp_path / ".venv" / "site-packages"
    site.mkdir(parents=True)
    dep = site / "settings.py"
    dep.write_text("answer = 41\n")
    assert key(entry) == previous
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    explicit = key(entry)
    assert explicit != previous
    dep.write_text("answer = 142\n")
    assert key(entry) != explicit


def test_search_root_order_participates_even_for_identical_files(tmp_path, monkeypatch, key):
    main = tmp_path / "main"
    main.mkdir()
    entry = _tree(main, 1, 64)
    left = tmp_path / "a"
    right = tmp_path / "b"
    left.mkdir()
    right.mkdir()
    (left / "helper.py").write_text("answer = 1")
    (right / "helper.py").hardlink_to(left / "helper.py")
    monkeypatch.setenv("PCC_PACKAGE_SITE", os.pathsep.join((str(left), str(right))))
    before = key(entry)
    monkeypatch.setenv("PCC_PACKAGE_SITE", os.pathsep.join((str(right), str(left))))
    assert key(entry) != before


@pytest.mark.parametrize("name,value", [
    ("PCC_PYTHON_IR_PASSES", "dce"),
    ("PCC_GPU_BACKEND", "metal"),
    ("PCC_PY_DEBUG_INFO", "1"),
    ("PCC_SELF_LINK", "cc"),
])
def test_compiler_output_settings_are_part_of_script_reuse(tmp_path, monkeypatch, key, name, value):
    entry = _tree(tmp_path, 1, 16)
    monkeypatch.delenv(name, raising=False)
    before = key(entry)
    monkeypatch.setenv(name, value)
    changed = key(entry)
    assert changed != before
    assert key(entry) == changed
    monkeypatch.delenv(name)
    assert key(entry) == before
    if name == "PCC_SELF_LINK":
        monkeypatch.setenv(name, " PCC ")
        assert key(entry) == before


def test_the_same_request_has_one_identity_for_both_drivers(tmp_path):
    entry = str(_tree(tmp_path, 2, 64))
    primary = cli_bootstrap._python_run_cache_key(entry, **_KEY_ARGS)
    assert cli_core._python_run_cache_key(entry, gpu_backend=None, **_KEY_ARGS) == primary
    assert cli_core._python_run_cache_key(entry, gpu_backend="metal", **_KEY_ARGS) != primary
    assert cli_core._python_run_cache_key(entry, gpu_backend=None, target_triple="arm64-apple-darwin",
                                         **_KEY_ARGS) != primary


def test_non_ascii_module_and_linker_names_use_the_entire_text(tmp_path):
    entry = str(_tree(tmp_path, 2, 64))
    # Two legal module names whose first characters have equal low bytes.
    names = ["a", "š"]
    assert len({cli_bootstrap._python_run_cache_key(entry, module_name=name, **_KEY_ARGS)
                for name in names}) == 2
    assert len({cli_core._python_run_cache_key(entry, gpu_backend=None, link_args=["-l" + name], **_KEY_ARGS)
                for name in names}) == 2


def test_cost_is_linear_in_file_count_not_in_bytes(tmp_path: Path) -> None:
    small = _tree(tmp_path / "small", 400, 200)
    fat = _tree(tmp_path / "fat", 400, 200_000)
    os.environ["PCC_PACKAGE_SITE"] = str(tmp_path / "small")
    try:
        started = time.time()
        _key(small)
        small_seconds = time.time() - started
        os.environ["PCC_PACKAGE_SITE"] = str(tmp_path / "fat")
        started = time.time()
        _key(fat)
        fat_seconds = time.time() - started
    finally:
        os.environ.pop("PCC_PACKAGE_SITE", None)
    # 1000x the bytes, same file count: content hashing showed up as a
    # proportional slowdown, identity hashing does not.
    assert fat_seconds < small_seconds * 8 + 1.0, (small_seconds, fat_seconds)


def test_an_edit_changes_the_key(tmp_path: Path) -> None:
    entry = _tree(tmp_path / "edit", 8, 64)
    os.environ["PCC_PACKAGE_SITE"] = str(tmp_path / "edit")
    try:
        before = _key(entry)
        target = tmp_path / "edit" / "wide_pkg" / "mod_3.py"
        original = target.read_text(encoding="utf-8")
        target.write_text(original + "VALUE = 1\n", encoding="utf-8")
        grew = _key(entry)
        # Same size, new mtime: rewrite the original content with a later stamp.
        target.write_text(original, encoding="utf-8")
        os.utime(target, ns=(1, 1_700_000_000_000_000_000))
        restamped = _key(entry)
    finally:
        os.environ.pop("PCC_PACKAGE_SITE", None)
    assert before != grew
    assert before != restamped


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
@pytest.mark.parametrize("count", [4, 16, 64])
def test_source_walk_visits_each_alias_but_never_an_ancestor(tmp_path, monkeypatch, count):
    root = tmp_path / "app"
    script = _tree(root, count, 24)
    subtree = root / "wide_pkg"
    outside = tmp_path / "dependency"
    outside.mkdir()
    shared = outside / "shared.py"
    shared.write_text("answer = 40\n")
    for alias in ("a", "b"):
        (root / alias).symlink_to(outside, target_is_directory=True)
    expected = sorted(str(p) for p in [
        script, *subtree.glob("*.py"), root / "a/shared.py", root / "b/shared.py",
    ])
    monkeypatch.delenv("PCC_PACKAGE_SITE", raising=False)
    original = _key(script)
    link = subtree / "up"
    link.symlink_to(root, target_is_directory=True)
    assert cli_shared_paths._iter_py_sources_under(str(root)) == expected
    cyclic = _key(script)
    assert original != cyclic == _key(script)
    assert cyclic == cli_core._python_run_cache_key(str(script), gpu_backend=None, **_KEY_ARGS)
    link.unlink()
    link.symlink_to(subtree, target_is_directory=True)
    assert _key(script) not in (original, cyclic)
    link.unlink()
    assert _key(script) == original
    shared.write_text("answer = 420\n")
    assert _key(script) != original


@pytest.mark.parametrize("name", [
    "pcc-package.json", "extension.so", "plugin.dylib", "native.pyd", "data.DLL",
    "unsupported.cpython-315-darwin.so",
])
def test_script_key_tracks_installed_package_inputs(tmp_path, monkeypatch, key, name):
    entry = _tree(tmp_path, 1, 15)
    site = tmp_path / "site"
    package = site / "installed"
    package.mkdir(parents=True)
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    artifact = package / name
    original = key(entry)
    artifact.write_bytes(b"aa")
    added = key(entry)
    assert original != added
    before = artifact.stat()
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"bb")
    os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
    replacement.replace(artifact)
    assert key(entry) != added
    assert cli_shared_paths._iter_py_sources_under(str(site)) == []
    artifact.unlink()
    assert key(entry) == original


def test_unrelated_files_are_not_stamped_in_a_wide_directory(tmp_path, monkeypatch):
    root = tmp_path / "app"
    script = _tree(root, 8, 24)
    for i in range(64):
        (root / f"unused{i}.dat").write_bytes(b"unused")
    checked = []
    stat = os.stat

    def observe(path, *args, **kwargs):
        checked.append(path)
        return stat(path, *args, **kwargs)

    with monkeypatch.context() as guard:
        guard.delenv("PCC_PACKAGE_SITE", raising=False)
        guard.setattr(os, "stat", observe)
        assert _key(script)
    assert not any(str(path).endswith(".dat") for path in checked)
    assert checked.count(str(root / "wide_pkg/mod_0.py")) == 1
