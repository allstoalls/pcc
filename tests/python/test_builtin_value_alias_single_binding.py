"""An assignment of a builtin is a compile-time alias only for a name bound once.

CPython: a name holds the value of the binding that ran last. ``X = int`` in
one branch of an ``if`` and ``X = str`` in the other leave X as whichever
branch ran.

pcc lowered ``X = <builtin>`` (int, object, bytes, ...) by registering X as a
compile-time alias of that builtin, and later code read the alias instead of
the variable. The alias was registered in emission order, so after
``if ...: X = int / else: X = str`` every later read was str, whichever
branch ran; a fallback ``ABC = object`` in an ``except ImportError`` handler
that never ran made ``class Base(ABC)`` a subclass of object. A name with
another binding in its scope (a second assignment, an import, a loop or
``with`` target, a function's ``global`` statement, ...) is now an ordinary
variable; the alias stays for a name assigned once.
"""

import os
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_exports import scope_binding_counts
from pcc.frontends.python.py_lift import parse_and_lift


PROGRAM = textwrap.dedent(
    """
    import sys
    if len(sys.argv) < 5:
        X = int
    else:
        X = str
    try:
        from abc import ABC
    except ImportError:
        ABC = object
    ONCE = bytes


    def read():
        return X


    class Base(ABC):
        pass


    print(X, read(), X("7"), ABC, [c.__name__ for c in Base.__mro__], ONCE is bytes, ONCE(2))
    """
).lstrip()
OUTPUT = "<class 'int'> <class 'int'> 7 <class 'abc.ABC'> ['Base', 'ABC', 'object'] True b'\\x00\\x00'\n"


def _codegen(source):
    module = type_infer.infer_module(parse_and_lift(source, "aliased.py", "aliased"))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    codegen.generate(module)
    return codegen


def test_scope_binding_counts():
    module = parse_and_lift(
        textwrap.dedent(
            """
            import os.path, json as js
            from abc import ABC
            A = 1
            if A:
                B = int
            else:
                B = str
            for C in ():
                pass
            with open("f") as D:
                pass
            try:
                ABC = 2
            except ImportError as E:
                del A


            def f(p):
                global G
                p = 1


            class K:
                pass
            G = 1
            """
        ),
        "counts.py",
        "counts",
    )
    counts = scope_binding_counts(module.body)
    assert {name: counts.get(name, 0) for name in ("os", "js", "ABC", "A", "B", "C", "D", "E", "f", "G", "K", "p")} == {
        "os": 1, "js": 1, "ABC": 2, "A": 2, "B": 2, "C": 1, "D": 1, "E": 1, "f": 1, "G": 2, "K": 1, "p": 0,
    }
    function = module.body[-3]
    assert scope_binding_counts(function.body, [arg.name for arg in function.args], False) == {"p": 2}


def test_alias_only_for_a_name_assigned_once():
    codegen = _codegen(
        "import sys\n"
        "if sys.argv:\n    X = int\nelse:\n    X = str\n"
        "try:\n    from abc import ABC\nexcept ImportError:\n    ABC = object\n"
        "ONCE = bytes\n"
    )
    aliases = codegen._native_builtin_value_aliases
    assert "X" not in aliases and "ABC" not in aliases
    assert aliases.get("ONCE") == "builtins.bytes"


def test_reference_output():
    result = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")


@pytest.mark.integration
def test_native_program_matches_cpython(tmp_path, pcc_runtime_archive):
    source = tmp_path / "aliased.py"
    source.write_text(PROGRAM)
    binary = source.with_suffix("")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, OUTPUT, "")
