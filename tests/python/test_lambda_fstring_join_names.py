"""An f-string with several parts in a lambda names no free variable.

The lifter joins f-string parts with ``__pcc_fstring_concat`` and formats each
field with ``format``; both calls carry ``Call.builtin_callee``. The lambda
free-name collectors treated that join as a program name that is neither
local, global nor builtin, so ``lambda: f"{x} {i}"`` was rejected as having a
free variable and the module failed to compile ("Layer 1 does not handle
expression Lambda"). Only such a call's operands are the program's names.
"""

from __future__ import annotations

import subprocess
import sys

_SOURCE = '''
x = 1.5
i = 3


def show(name, fn):
    print(name, fn())


show("module", lambda: f"{x} {i}")


def local(tag):
    count = 2
    return lambda: f"{tag}:{count!r} {x:>6}"


show("local", local("t"))
show("nested", lambda: [f"{v}-{i}" for v in (1, 2)])
'''


def test_fstring_join_lambdas_lower_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "fstring_lambdas.py"
    out = tmp_path / "fstring_lambdas.ll"
    src.write_text(_SOURCE, encoding="utf-8")
    compile_python(str(src), str(out), emit_llvm_only=True, ir_scaffold_mode="on")
    assert "__pcc_fstring_concat" not in out.read_text(encoding="utf-8")


def test_fstring_join_lambdas_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "fstring_lambdas.py"
    exe = tmp_path / "fstring_lambdas.out"
    src.write_text(_SOURCE, encoding="utf-8")
    compile_python(str(src), str(exe), ir_scaffold_mode="on", backend="self")
    run = subprocess.run([str(exe)], text=True, capture_output=True, timeout=60)
    reference = subprocess.run(
        [sys.executable, str(src)], text=True, capture_output=True, timeout=60, check=True
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == reference.stdout
    assert run.stdout.splitlines() == ["module 1.5 3", "local t:2    1.5", "nested ['1-3', '2-3']"]
