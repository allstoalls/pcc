"""A program's entry script imported by its own name.

CPython runs the script as ``__main__``. ``import cython`` in Cython's
``Cython.Utils`` then finds no ``sys.modules`` entry named ``cython``, so it
executes ``cython.py`` again as a second, separate module, whose ``else``
branch imports ``Cython.Shadow``. pcc compiled the entry under its file name
and gave that import the running ``__main__`` module, whose namespace has no
``declare``. The entry is now ``__main__`` whenever a module of the closure
imports its name, and the file is compiled once more as the imported module.
The program prints the same in CPython and compiled with pcc's self backend,
through the serial and the parallel frontend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

_FILES = {
    "main.py": '''
        print("run", __name__)
        if __name__ == "__main__":
            import helper
            helper.run()
            import main
            print(main is helper.main, main.__name__, main.VALUE)
            import later
            later.show()
            print(main.counter(), main.counter(), helper.main.counter())
        else:
            VALUE = "imported"
            _count = [0]

            def counter():
                _count[0] += 1
                return _count[0]
    ''',
    "helper.py": '''
        import main


        def run():
            print(main.VALUE, main.__name__)
    ''',
    "later.py": '''
        from main import VALUE as copied
        import main as again


        def show():
            import main
            print("lazy", main is again, copied, again.__name__)
    ''',
}


@pytest.mark.parametrize("jobs", ("1", "2"), ids=("serial", "parallel"))
def test_entry_script_imported_by_its_name_runs_again(tmp_path, monkeypatch, jobs):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", jobs)
    for name, text in _FILES.items():
        (tmp_path / name).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    main = tmp_path / "main.py"
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    assert expected.stdout.splitlines()[:2] == ["run __main__", "run main"]
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout


def test_closure_names_the_self_imported_entry_main(tmp_path):
    from pcc.frontends.python.pipeline_dependency_closure import (
        _collect_relative_module_closure,
    )

    for name, text in _FILES.items():
        (tmp_path / name).write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    srcs, mods = _collect_relative_module_closure(str(tmp_path / "main.py"))
    entry = str(tmp_path / "main.py")
    assert mods[0] == "__main__" and srcs[0] == entry
    assert mods.count("main") == 1 and srcs[mods.index("main")] == entry
    # A script nobody imports keeps its own name.
    (tmp_path / "alone.py").write_text("import helper\n", encoding="utf-8")
    srcs, mods = _collect_relative_module_closure(str(tmp_path / "alone.py"))
    assert mods[0] == "alone" and "__main__" not in mods
