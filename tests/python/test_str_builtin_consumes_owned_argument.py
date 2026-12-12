"""PY-P0-CONSUMER-BOUNDARY-OWNERSHIP-LEDGER (str instance): ``str(x)`` on the
generic ``py_obj_str`` path borrows its operand, so an owned temporary produced
by the argument expression must be released exactly once -- symmetric with the
already-fixed ``repr``/``ascii``/``hash`` single-argument builtins. A borrowed
operand (a plain name) must not lose its caller's reference (a double free).

The slot-call lowering holds the operand in its own argument root: an owned
temporary is stored there, a borrowed name is copied in with
``pcc_gc_root_copy_local``, which adds one owner. ``py_obj_str`` reads that
root and the root is cleared after the call, releasing exactly the reference
the root holds. The executed program counts live instances through
``__del__`` and must print what CPython prints.
"""
from __future__ import annotations

import os
import re
import subprocess

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


IR_PROGRAM = """
class T:
    def kind(self) -> int:
        return 1


def direct() -> str:
    return str(T())


def bound(x) -> str:
    return str(x)
"""


def _run(cmd, **kw):
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    return subprocess.run(cmd, text=True, capture_output=True, env=env, **kw)


def test_str_releases_owned_argument_and_not_borrowed(tmp_path):
    src = tmp_path / "ir.py"
    src.write_text(IR_PROGRAM, encoding="utf-8")
    out = tmp_path / "ir.ll"
    build = _run(
        [
            "uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", "--python-library", f"--emit-llvm={out}",
            str(src),
        ],
        timeout=600,
    )
    assert build.returncode == 0, build.stderr
    ir_text = out.read_text(encoding="utf-8")

    def body(suffix: str) -> str:
        m = re.search(
            r"^define [^\n]*@user_\w*_" + suffix + r"\((?:.|\n)*?^\}",
            ir_text,
            re.MULTILINE,
        )
        assert m is not None, f"no definition for {suffix}"
        return m.group(0)

    def operand_root(text: str) -> tuple[str, int]:
        """The argument root ``py_obj_str`` reads, and where it is called."""
        call = re.search(r"@py_obj_str\(ptr (%[\w.]+)\)", text)
        assert call is not None, text
        load = re.search(
            re.escape(call.group(1)) + r" = load ptr, ptr (%[\w.]+)", text,
        )
        assert load is not None, text
        return load.group(1), call.end()

    # direct(): the owned T() is stored in the argument root, and the root is
    # cleared after py_obj_str, releasing the instance exactly once.
    direct = body("direct")
    root, after = operand_root(direct)
    assert re.search(
        r"@pcc_gc_store_root\(ptr " + re.escape(root) + r", ptr null\)",
        direct[after:],
    ), "str(T()) leaked its owned argument (its root is never cleared):\n" + direct

    # bound(x): the parameter is copied into the argument root with a new
    # owner, so clearing the root releases only that copy.
    bound = body("bound")
    root_b, after_b = operand_root(bound)
    assert re.search(
        r"@pcc_gc_root_copy_local\(ptr " + re.escape(root_b) + r", ptr %x\.addr",
        bound,
    ), "str(borrowed) does not copy its parameter into an owning root:\n" + bound
    assert re.search(
        r"@pcc_gc_store_root\(ptr " + re.escape(root_b) + r", ptr null\)",
        bound[after_b:],
    ), bound


PROGRAM = '''\
import weakref

alive = [0]
refs = []


class T:
    def __init__(self):
        alive[0] += 1
        refs.append(weakref.ref(self))

    def __del__(self):
        alive[0] -= 1


class S:
    def __init__(self):
        alive[0] += 1

    def __del__(self):
        alive[0] -= 1

    def __str__(self):
        return "s"


def direct() -> str:
    return str(T())


def with_str() -> str:
    return str(S())


def bound(x) -> str:
    return str(x)


for _ in range(1000):
    direct()
print("direct alive", alive[0], "live refs", sum(1 for r in refs if r() is not None))
for _ in range(1000):
    with_str()
print("with __str__ alive", alive[0])
kept = T()
for _ in range(1000):
    bound(kept)
print("bound alive", alive[0], "kept", type(kept).__name__)
del kept
print("after del", alive[0])
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_str_of_temporaries_frees_them_like_cpython(tmp_path):
    """str(T()) a thousand times leaves no instance alive; str(x) keeps x."""
    source = tmp_path / "str_owned_argument.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "direct alive 0 live refs 0" in expected
    assert _run_pcc(source, tmp_path) == expected
