"""``sys.platform`` lowers to ``py_sys_platform_str`` (a constant).

The platform string ("darwin"/"linux"/"win32"/...) is picked at C
compile time, so reading sys.platform takes one runtime call and
allocates a fresh PyStr each time — no CPython import or dynamic
attribute access.
"""
from __future__ import annotations

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest


_REPO_ROOT = Path(__file__).absolute().parents[2]
_BUILD = _REPO_ROOT / "build"
_BUILD.mkdir(parents=True, exist_ok=True)


def _compile_to_ll(source: str, name: str, *, mode: str) -> str:
    from pcc.frontends.python.pipeline import compile_python

    src = _BUILD / f"{name}.py"
    out = _BUILD / f"{name}.ll"
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src), str(out),
        emit_llvm_only=True,
        ir_scaffold_mode=mode,
    )
    return out.read_text(encoding="utf-8")


def _function_body(ir_text: str, fn_name_suffix: str) -> str | None:
    pattern = re.compile(
        r"define\s+[^\n]*?@[A-Za-z0-9_]*"
        + re.escape(fn_name_suffix)
        + r"\s*\([^)]*\)[^{]*\{(.+?)\n\}",
        re.DOTALL,
    )
    m = pattern.search(ir_text)
    return m.group(1) if m else None


@pytest.mark.parametrize("mode", ["off", "on"])
def test_sys_platform_dispatches_to_native(mode):
    program = textwrap.dedent(
        """
        import sys

        def f() -> str:
            return sys.platform
        """
    )
    ir = _compile_to_ll(program, f"plat_{mode}", mode=mode)
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_sys_platform_str" in body, body
    assert "cpy.get.platform" not in body, body
    assert "cpy.import.sys" not in body, body


@pytest.mark.parametrize("mode", ["off", "on"])
def test_sys_platform_compare_eq(mode):
    program = textwrap.dedent(
        """
        import sys

        def is_darwin() -> bool:
            return sys.platform == "darwin"
        """
    )
    ir = _compile_to_ll(program, f"plat_eq_{mode}", mode=mode)
    body = _function_body(ir, "is_darwin")
    assert body is not None
    assert "@py_sys_platform_str" in body, body
    assert "cpy.get.platform" not in body, body


@pytest.mark.parametrize("mode", ["off", "on"])
def test_sys_executable_dispatches_to_native(mode):
    program = textwrap.dedent(
        """
        import sys

        def f() -> str:
            return sys.executable
        """
    )
    ir = _compile_to_ll(program, f"sys_executable_{mode}", mode=mode)
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_sys_executable_str" in body, body
    assert "cpy.get.executable" not in body, body
    assert "cpy.import.sys" not in body, body


def test_sys_executable_can_feed_native_os_path():
    program = textwrap.dedent(
        """
        import os
        import sys

        def f() -> str:
            return os.path.dirname(sys.executable)
        """
    )
    ir = _compile_to_ll(program, "sys_executable_os_path", mode="on")
    body = _function_body(ir, "f")
    assert body is not None
    assert "@py_sys_executable_str" in body, body
    assert "@py_os_path_dirname" in body, body
    assert "cpy.fn.dirname" not in body, body
    assert "cpy.get.executable" not in body, body


def test_platform_guard_respects_shadowed_sys(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "shadow.py"
    out = tmp_path / "shadow.ll"
    src.write_text(textwrap.dedent("""
        import sys
        from pcc.extern import extern, c_int
        probe = extern("platform_probe", (), c_int)

        def native():
            if sys.platform == "darwin":
                return probe()
            return 0

        def shadow(sys):
            if sys.platform == "darwin":
                return probe()
            return 0
    """), encoding="utf-8")
    compile_python(str(src), str(out), emit_llvm_only=True, ir_scaffold_mode="on",
                   target_triple="aarch64-unknown-linux-gnu")
    ir = out.read_text(encoding="utf-8")
    assert "@platform_probe(" not in _function_body(ir, "native")
    assert "@platform_probe(" in _function_body(ir, "shadow")


def test_sys_executable_names_the_started_file(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    bindir = tmp_path / "bin"
    bindir.mkdir()
    exe = bindir / "prog.out"
    src.write_text(
        textwrap.dedent(
            """
            import os
            import sys

            if "--move" in sys.argv:
                os.environ["PATH"] = "/nowhere"
                os.chdir("/")
            print(sys.executable)
            """
        ).lstrip(),
        encoding="utf-8",
    )
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    link = tmp_path / "linked.out"
    link.symlink_to(exe)
    here = os.path.realpath(tmp_path)
    environment = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"])

    def reported(command, *arguments):
        run = subprocess.run(
            [command, *arguments], executable=str(exe), cwd=here, env=environment,
            capture_output=True, text=True, timeout=20,
        )
        assert run.returncode == 0, run.stderr
        return run.stdout.rstrip("\n")

    # The same answers as CPython gives for its own argv[0].
    assert reported(str(exe)) == str(exe)
    assert reported(str(link)) == str(link)
    assert reported("prog.out") == str(exe)
    assert reported("./bin/prog.out") == os.path.join(here, "bin/prog.out")
    assert reported("bin/../bin/prog.out") == os.path.join(here, "bin/../bin/prog.out")
    assert reported("no-such-program") == ""
    # It stays the same when the program changes its directory and PATH.
    assert reported("prog.out", "--move") == str(exe)
    assert reported("./bin/prog.out", "--move") == os.path.join(here, "bin/prog.out")

