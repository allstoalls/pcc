"""``shutil.which`` of a native program."""
from __future__ import annotations

import subprocess
import sys
import textwrap


def test_native_shutil_which_runtime_matches_present_and_missing(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        textwrap.dedent(
            """
            import shutil

            def main() -> None:
                print(shutil.which("sh") is not None)
                print(shutil.which("pcc_missing_command_zzz") is None)

            if __name__ == "__main__":
                main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == "True\nTrue\n"


def test_native_shutil_which_path_keyword_matches_cpython(tmp_path):
    # which(cmd, path=...) fell back to CPython, so pcc.package.toolchain
    # ._find_tool was a no-libpython stub and pcc1 build-exec failed.
    import os
    import shutil
    import sys

    from pcc.frontends.python.pipeline import compile_python

    name = "pcc-probe-tool.bat" if os.name == "nt" else "pcc-probe-tool"
    tool = tmp_path / "bin" / name
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    (tmp_path / "bin" / "not-executable").write_text("")
    src = tmp_path / "which_path.py"
    exe = tmp_path / "which_path.out"
    src.write_text(
        textwrap.dedent(
            f"""
            import shutil

            BIN = {str(tool.parent)!r}
            TOOL = {name!r}
            FOUND = {str(tool)!r}
            BOTH = {"/nonexistent" + os.pathsep + str(tool.parent)!r}

            def main() -> None:
                print(shutil.which(TOOL, path=BIN) == FOUND)
                print(shutil.which(TOOL, path=BOTH) == FOUND)
                print(shutil.which(TOOL, path="/nonexistent"))
                print(shutil.which(TOOL, path=""))
                print(shutil.which("not-executable", path=BIN))
                print(shutil.which("sh", path=None) == shutil.which("sh"))

            main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    native = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert native.returncode == 0, native.stderr
    ref = subprocess.run([sys.executable, str(src)], capture_output=True, text=True, timeout=20)
    assert ref.returncode == 0, ref.stderr
    assert native.stdout == ref.stdout == "True\nTrue\nNone\nNone\nNone\nTrue\n"
    assert shutil.which("sh") is not None
def test_which_skips_directories_and_reads_empty_entries_as_the_current_one(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    first, second = tmp_path / "first", tmp_path / "second"
    (first / "tool").mkdir(parents=True)
    second.mkdir()
    for name in (second / "tool", tmp_path / "here"):
        name.write_text("", encoding="utf-8")
        name.chmod(0o755)
    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        "import shutil\n"
        "import sys\n"
        "for name in ('tool', 'here', 'second/tool', 'first/tool', 'second/none'):\n"
        "    print(shutil.which(name, path=sys.argv[1]))\n",
        encoding="utf-8",
    )
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    for path in (f"{first}:{second}", f"{first}/:", ":", ""):
        run = subprocess.run([str(exe), path], capture_output=True, text=True, timeout=20,
                             cwd=tmp_path)
        expected = subprocess.run([sys.executable, str(src), path], capture_output=True, text=True,
                                  timeout=20, cwd=tmp_path)
        assert (run.returncode, run.stdout) == (0, expected.stdout), (path, run.stderr)
