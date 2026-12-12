"""``math.factorial(n)`` native, bignum-correct, no-libpython.

Was a libpython fallback. Added a frontend-inline lowering in `native_math.py`
(registered as the `math.factorial` alias): a product loop via the bignum-aware
`py_int_mul` (n! overflows i64 at n>=21), with a negative-arg ValueError guard.
No runtime change.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap


def test_math_factorial_matches_cpython(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "mf.py"
    exe = tmp_path / "mf.out"
    src.write_text(textwrap.dedent("""
        import math

        def main() -> None:
            print(math.factorial(5))
            print(math.factorial(0))
            print(math.factorial(1))
            print(math.factorial(10))
            print(math.factorial(20))
            print(math.factorial(25))
            print(math.gcd(12, 8))
            try:
                math.factorial(-3)
            except ValueError as e:
                print("VE:", type(e).__name__)

        if __name__ == "__main__":
            main()
        """).lstrip(), encoding="utf-8")
    compile_python(
        str(src), str(exe),
        ir_scaffold_mode="on", backend="self",
    )
    cpython = subprocess.run(
        [sys.executable, str(src)], capture_output=True, text=True, timeout=30,
    ).stdout
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == cpython


def test_math_factorial_and_isqrt_results_feed_other_operations(tmp_path):
    """The results are new references consumed by arithmetic, loops and names.

    ``2 * math.factorial(3)`` used to stop compilation with PCC-PY-COMPILE-001
    (a slot-call operand without an owned result), and every factorial step
    leaked the previous product and the boxed factor.
    """
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "mo.py"
    exe = tmp_path / "mo.out"
    src.write_text(textwrap.dedent("""
        import math

        def main() -> None:
            print(2 * math.factorial(3))
            print(math.factorial(21) + 1)
            print(math.isqrt(10 ** 30 + 1) * 3)
            total = 0
            for i in range(60):
                total = (total * 7 + math.factorial(i)) % 1000000007
                math.factorial(i)
            print(total)
            x = math.factorial(30)
            print(x * x - math.factorial(29))
            print(math.isqrt(math.factorial(40)))

        if __name__ == "__main__":
            main()
        """).lstrip(), encoding="utf-8")
    compile_python(str(src), str(exe), ir_scaffold_mode="on", backend="self")
    cpython = subprocess.run(
        [sys.executable, str(src)], capture_output=True, text=True, timeout=30,
    ).stdout
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout == cpython


def test_python_library_native_math_results_are_owned_operands(tmp_path):
    """--python-library compiles (no stdlib provider) lower math.factorial and
    math.isqrt natively. Their results are new references handed to the
    consuming operand slot, and each factorial step releases the previous
    product and the boxed factor after py_int_mul. Before, the operand form
    failed with PCC-PY-COMPILE-001 and every step leaked two objects.
    """
    import re

    from pcc.frontends.python.pipeline import compile_python
    from tests.owned_ir_validation import verify_ir_text

    source = tmp_path / "nm.py"
    source.write_text(
        "import math\n"
        "def f(n: int, m: int):\n"
        "    return 2 * math.factorial(n) + m * math.isqrt(n)\n",
        encoding="utf-8",
    )
    target = tmp_path / "nm.ll"
    compile_python(str(source), str(target), backend="self",
                   emit_llvm_only=True, python_library=True)
    text = target.read_text(encoding="utf-8")
    verify_ir_text(text)
    body = re.search(r"^define[^\n]*@user_nm_f\([^\n]*\{\n(.*?)^\}", text, re.M | re.S)[1]
    lines = [line.strip() for line in body.splitlines()]
    mul = next(i for i, line in enumerate(lines) if "@py_int_mul(" in line)
    product = lines[mul].split(" = ", 1)[0]
    operands = re.search(r"@py_int_mul\(ptr (%[\w.]+), ptr (%[\w.]+)\)", lines[mul]).groups()
    assert lines[mul + 1] == f"call void (ptr) @pcc_gc_release(ptr {operands[1]})"
    assert lines[mul + 2] == f"call void (ptr) @pcc_gc_release(ptr {operands[0]})"
    assert lines[mul + 3].startswith("%err.null") and f"icmp eq ptr {product}, null" in lines[mul + 3]
    assert "@py_int_isqrt(" in body
