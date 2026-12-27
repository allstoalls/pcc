"""Native CLI ownership checks against an explicitly selected fresh pcc1.

Run after building pcc1 with PCC1_BINARY and its matching PCC_RUNTIME_ARCHIVE.
An empty PATH denies external filesystem/compiler helpers; every program has a
function and must print its actual native result.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

_PROGRAM = "def main():\n    print(6 * 7)\n\nmain()\n"


@pytest.fixture
def native_cli(tmp_path):
    selected = os.environ.get("PCC1_BINARY")
    assert selected, "set PCC1_BINARY to a compiler built from the tested source"
    compiler = Path(selected).resolve()
    assert compiler.is_file(), compiler
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    cache = tmp_path / "run-cache"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_DISABLE_PY_RUN_CACHE", None)
    env.update({
        "PATH": "",
        "PCC_HOST_PYTHON": str(tmp_path / "denied-host-python"),
        "PCC_HOST_PCC": str(tmp_path / "denied-host-pcc"),
        "PCC_PY_RUN_CACHE_DIR": str(cache),
        "TMPDIR": str(scratch),
    })
    return compiler, env, scratch, cache


def _run(native_cli, argv, *, source=None):
    compiler, env, _scratch, _cache = native_cli
    result = subprocess.run(
        [str(compiler), *argv], env=env, input=source,
        capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ""
    return result.stdout


def test_native_sync_help_preserves_command_dispatch(native_cli):
    result = _run(native_cli, ["sync", "--help"])
    assert "usage: pcc sync" in result
    assert "--lock" in result


@pytest.mark.parametrize("kind", ["command", "stdin"])
def test_native_inline_source_executes_without_external_filesystem_tools(native_cli, kind):
    if kind == "command":
        output = _run(native_cli, ["-c", _PROGRAM])
    else:
        output = _run(native_cli, ["-"], source=_PROGRAM)
    assert output == "42\n"
    assert list(native_cli[2].iterdir()) == []


def test_native_run_cache_publishes_and_reuses_without_external_filesystem_tools(native_cli, tmp_path):
    source = tmp_path / "program.py"
    source.write_text(_PROGRAM)
    assert _run(native_cli, [str(source)]) == "42\n"
    cache = native_cli[3]
    files = sorted(path for path in cache.rglob("*") if path.is_file())
    assert files, "script execution must publish a cached native executable"
    assert not any(".tmp." in path.name for path in files)
    identity = [(path, path.stat().st_mtime_ns, path.read_bytes()) for path in files]
    assert _run(native_cli, [str(source)]) == "42\n"
    assert identity == [(path, path.stat().st_mtime_ns, path.read_bytes()) for path in files]
    assert list(native_cli[2].iterdir()) == []


def test_run_after_same_stamp_import_replacement(native_cli, tmp_path):
    source = tmp_path / "program.py"
    dependency = tmp_path / "dependency.py"
    source.write_text("import dependency\ndef main():\n    print(dependency.answer())\nmain()\n")
    dependency.write_text("def answer():\n    return 1\n")
    assert _run(native_cli, [str(source)]) == "1\n"
    stamp = dependency.stat()
    swap = tmp_path / "next"
    swap.write_text("def answer():\n    return 2\n")
    os.utime(swap, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    swap.replace(dependency)
    assert _run(native_cli, [str(source)]) == "2\n"
    assert _run(native_cli, [str(source)]) == "2\n"


def test_run_cache_observes_importable_build_directory(native_cli, tmp_path):
    """An importable directory can have the same name as a build output."""
    root = tmp_path / "app"
    directory = root / "build"
    directory.mkdir(parents=True)
    source = root / "entry.py"
    source.write_text("from build import settings\ndef main(): return settings.answer()\nprint(main())\n")
    dependency = directory / "settings.py"
    dependency.write_text("def answer(): return 1\n")
    assert _run(native_cli, [str(source)]) == "1\n"
    cache = native_cli[3]
    assert len(set(cache.rglob("entry"))) == 1
    before = dependency.stat()
    replacement = tmp_path / "replacement"
    replacement.write_text("def answer(): return 2\n")
    os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
    replacement.replace(dependency)
    assert _run(native_cli, [str(source)]) == "2\n"
    products = set(cache.rglob("entry"))
    assert len(products) == 2
    assert _run(native_cli, [str(source)]) == "2\n"
    assert set(cache.rglob("entry")) == products


def test_cache_hits_recheck_a_changed_installed_extension_abi(native_cli, tmp_path):
    compiler, env, _, cache = native_cli
    site = tmp_path / "site"
    package = site / "sample_cache_package"
    package.mkdir(parents=True)
    (package / "pcc-package.json").write_text("{}")
    (package / "__init__.py").write_text("def answer():\n    return 42\n")
    script = tmp_path / "app.py"
    script.write_text("from sample_cache_package import answer\ndef main():\n    print(answer())\nmain()\n")
    env["PCC_PACKAGE_SITE"] = str(site)
    assert _run(native_cli, [str(script)]) == "42\n"
    image, = [path for path in cache.rglob("*") if path.is_file()]
    assert image.name == script.stem
    identity = image.stat()
    added = package / "unused.cpython-315-darwin.so"
    added.write_bytes(b"incompatible extension label")
    result = subprocess.run([str(compiler), str(script)], env=env, capture_output=True,
                            text=True, timeout=300)
    assert result.returncode != 0 and "PCC-PKG-004" in result.stdout + result.stderr, result
    assert "42" not in result.stdout.splitlines()
    added.unlink()
    assert _run(native_cli, [str(script)]) == "42\n"
    assert image.stat().st_ino == identity.st_ino and image.stat().st_mtime_ns == identity.st_mtime_ns


def test_unsupported_emit_requests_do_not_launch_a_python_program(native_cli, tmp_path):
    compiler, env, _scratch, cache = native_cli
    source = tmp_path / "entry.py"
    source.write_text("def main(): print('unexpected run')\nmain()\n")
    for flag in ("--emit-obj", "--emit-asm", "--emit-shared"):
        output = tmp_path / "artifact"
        result = subprocess.run(
            [str(compiler), flag, str(output), str(source)],
            env=env, capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 1 and not result.stdout
        assert flag in result.stderr and "Python inputs" in result.stderr
        assert not output.exists() and not list(cache.rglob("entry"))


@pytest.mark.parametrize("flags", [[], ["--no-cache"]], ids=["ordinary", "full"])
def test_script_can_use_the_native_interpreter_again(native_cli, tmp_path, flags):
    """https://docs.python.org/3.15/library/sys.html#sys.executable"""
    from scripts.verify_nolibpython import check_native_linkage

    source = tmp_path / "driver with spaces.py"
    source.write_text(
        'import subprocess, sys\n'
        'def main():\n'
        '    print(sys.executable)\n'
        '    print(sys.argv[0], sys.argv[1:])\n'
        '    if sys.argv[1:] == ["run child"]:\n'
        f'        print(subprocess.check_output([sys.executable, "-c", {_PROGRAM!r}], text=True).strip())\n'
        'main()\n'
    )
    compiler, env, _, cache = native_cli
    reference = subprocess.run(
        [sys.executable, "-I", str(source), "run child"],
        capture_output=True, text=True, timeout=30, check=True,
    )
    assert reference.stderr == ""
    interpreter, _, lines = reference.stdout.partition("\n")
    assert interpreter == sys.executable
    assert lines == f"{source} ['run child']\n42\n"
    check_native_linkage(compiler)
    expected = f"{compiler}\n{lines}"
    for _ in range(2):
        # Passing -c to the cached image by mistake takes the other branch
        # in main. It must never recursively start the test program.
        assert _run(native_cli, [*flags, str(source), "run child"]) == expected

    # Launching the very same file outside the runner has no interpreter.
    image, = [entry for entry in cache.rglob("*") if entry.is_file()]
    check_native_linkage(image)
    direct = subprocess.run(
        [str(image), "user argument"], capture_output=True, text=True, env=env, timeout=30,
    )
    assert (direct.returncode, direct.stdout, direct.stderr) == (
        0, f"{image}\n{image} ['user argument']\n", "",
    )


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_script_cache_tracks_directory_loops_and_package_aliases(native_cli, tmp_path):
    site = tmp_path / "application"
    site.mkdir()
    pkg = tmp_path / "outside"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    dependency = pkg / "values.py"
    dependency.write_text("def value(): return 21\n")
    for name in ("left", "right"):
        (site / name).symlink_to(pkg, target_is_directory=True)
    loop = site / "up"
    loop.symlink_to(site, target_is_directory=True)
    program = site / "entry.py"
    program.write_text("from left.values import value as a\nfrom right.values import value as b\n"
                       "def main(): return a()+b()\nprint(main())\n")
    cache = native_cli[3]
    assert _run(native_cli, [str(program)]) == "42\n"
    files = set(cache.rglob("entry"))
    assert len(files) == 1
    assert _run(native_cli, [str(program)]) == "42\n"
    assert set(cache.rglob("entry")) == files
    loop.unlink()
    assert _run(native_cli, [str(program)]) == "42\n"
    assert len(set(cache.rglob("entry"))) == 2
    dependency.write_text("def value(): return 31\n")
    assert _run(native_cli, [str(program)]) == "62\n"
