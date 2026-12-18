from __future__ import annotations

import subprocess
import textwrap

from pcc.frontends.python.pipeline import compile_python


def test_module_global_augassign_uses_module_storage(tmp_path):
    src = tmp_path / "module_augassign.py"
    src.write_text(
        textwrap.dedent(
            """
            xs = [1]
            xs += [2, 3]

            print(len(xs))
            print(xs[2])
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "module_augassign.out"

    compile_python(
        str(src),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["3", "3"]


def test_augassign_takes_a_tuple_without_parentheses(tmp_path):
    src = tmp_path / "tuple_augassign.py"
    src.write_text(
        textwrap.dedent(
            """
            t = (1,)
            t += 2, 3


            def extend(x):
                x += 4, *[5, 6]
                return x


            kinds = int, str
            kinds += bytes, float,
            items = [0]
            items += 7, 8
            print(t, extend(t))
            print(len(kinds), isinstance(1.5, kinds), isinstance([], kinds))
            print(items)
            """
        ).lstrip(),
        encoding="utf-8",
    )
    exe = tmp_path / "tuple_augassign.out"

    compile_python(
        str(src),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "(1, 2, 3) (1, 2, 3, 4, 5, 6)",
        "4 True False",
        "[0, 7, 8]",
    ]
