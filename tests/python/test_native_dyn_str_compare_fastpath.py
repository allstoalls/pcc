from __future__ import annotations

import re
import subprocess
import textwrap

from pcc.frontends.python.pipeline import compile_python


def _source() -> str:
    return textwrap.dedent(
        """
        def pick(flag: bool):
            if flag:
                return "load"
            return 7

        def truth(flag):
            print("True" if flag else "False")

        def main():
            x = pick(True)
            y = pick(False)
            # Tests take the predicate lowering. As values these comparisons
            # are the selected __eq__'s object (py_obj_richcompare).
            if x == "load":
                truth(1)
            else:
                truth(0)
            if "store" != x:
                truth(1)
            else:
                truth(0)
            if y == "load":
                truth(1)
            else:
                truth(0)
            print(x == "load", "store" != x, y == "load")

        main()
        """
    ).lstrip()


def test_dyn_str_compare_fastpath_preserves_semantics(tmp_path):
    src = tmp_path / "dyn_str_compare.py"
    src.write_text(_source(), encoding="utf-8")
    exe = tmp_path / "dyn_str_compare.out"

    compile_python(
        str(src),
        str(exe),
        backend="self",
        ir_scaffold_mode="on",
    )
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["True", "True", "False", "True True False"]


def test_dyn_str_compare_fastpath_uses_type_guarded_str_eq(tmp_path):
    src = tmp_path / "dyn_str_compare.py"
    src.write_text(_source(), encoding="utf-8")
    ll = tmp_path / "dyn_str_compare.ll"

    compile_python(
        str(src),
        str(ll),
        backend="self",
        ir_scaffold_mode="on",
        emit_llvm_only=True,
    )
    ir_text = ll.read_text(encoding="utf-8")
    # An exact str is compared with the literal in place; anything else keeps
    # the generic (``__eq__``-aware) comparison behind the guard.
    assert re.search(r"%text\.test\.type\.is[.\d]* = icmp eq i32 %text\.test\.type\.tag", ir_text)
    assert re.search(r"%text\.test\.agrees[.\d]* = icmp (eq|ne) i32 %text\.test\.piece", ir_text)
    assert re.search(r"%text\.test\.cmp[.\d]* = call i64 \(ptr, ptr\) @py_obj_(eq|ne)_value\(", ir_text)
    assert "obj.str.eq" not in ir_text
