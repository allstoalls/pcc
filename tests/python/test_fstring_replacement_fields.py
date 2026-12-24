"""f-string replacement fields hold any expression (PEP 701).

A field can reuse the enclosing quotes, span lines, hold comments and nest
further f-strings, and its format specification can hold fields of its own.
The compiler's parser and pcc's eval are compared with CPython's here without
a build; one program is compiled and run.
"""
from __future__ import annotations

import random
import subprocess
import sys

import pytest

from pcc.frontends.python.py_lex import LexError
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.py_parse import ParseError
from tests.python import parser_tree_as_ast
from tests.python.host_evaluator import run_eval

# "\{" is an invalid escape that still opens a field.
pytestmark = pytest.mark.filterwarnings("ignore::SyntaxWarning")

_NAMES = {"a": 5, "b": "xy", "w": 12, "p": 3, "f": 2.5, "d": {"k": 1}, "l": [1, 2, 3]}

_EXPRESSIONS = [
    '''f"{d["k"]} {'"'} {f"{b!r}"}"''',
    """f'{'a' if a else 'b'}' f'{'}'}{"{"}'""",
    "f'{a, b}' f'{a,}' f'{*l, a}' f'{ {a: b}[5]}'",
    "f'{a\n}' f'''{\na\n+ 1\n}'''",
    "f'{a # a comment } with ' a quote\n}'",
    "f'{a!r:>{w}}|{f:{w}.{p}f}|{b:{'*'}^{w}}|{a:{w!s:>3}}'",
    "f'{b:>{w # comment\n}}' f'{b:{f'>{w}'}}'",
    "f'{b:\\x3e8}' rf'{b:>8}\\n' f'{b:}'",
    "f'\\N{DIGIT ONE}{a}' f'\\{a}' rf'\\{a}\\N{a}'",
    "f'{{{a}}} {{}} }}{{'",
    "f'{a=}|{a = }|{ a= !s}|{f=:.3f}|{b=!a:>8}|{l[1:]=}'",
    "f'{(lambda x: x + 1)(a)} {(z := 7)} {a != 4} {a == 5=}'",
    "f'''{'''x\n}'''}''' 'tail' f'{a}'",
    "f'{b:>{'1' '0'}}{b!r}{b!s}{chr(233)!a}'",
]


@pytest.mark.parametrize("source", _EXPRESSIONS)
def test_fields_match_cpython(source):
    expected = eval(source, dict(_NAMES))
    assert run_eval((source, dict(_NAMES)), {}) == expected
    assert parser_tree_as_ast.evaluate(source, dict(_NAMES)) == expected


def _random_fstring(rnd, depth=0):
    quote = rnd.choice(["'", '"', "'''", '"""'])
    raw = rnd.random() < 0.25
    text = ["x", "{{", "}}", " ", "\u00e9", "\\{a}", ":", "!", "\u4e2d"]
    if not raw:
        text += ["\\n", "\\N{DIGIT ONE}", "\\x41", "\\'", '\\"']
    if len(quote) == 3:
        text.append("\n")
    values = ["a", "b", "w", "f", "d['k']", 'd["k"]', "l[1:]", "a, b", "(a)", "'}'", '"{"',
              "a if b else'q'", "[x for x in l]", "(z := 5)", "a != 4", "\na\n", "l[\n0]", "'''\n'''"]
    specs = ["", ":", ":>{w}", ":{'>'}{w}", ":>{w!s}", ":<8", ":^9", ":{w:{'d'}}", ":{f'>{w}'}", ":>{w \n}"]
    out = []
    for _ in range(rnd.randrange(1, 4)):
        out.append("".join(rnd.choice(text) for _ in range(rnd.randrange(3))))
        value = _random_fstring(rnd, depth + 1) if depth < 3 and rnd.random() < 0.3 else rnd.choice(values)
        out.append("{" + rnd.choice(["", " "]) + value + rnd.choice(["", "", "", "=", " = "])
                   + rnd.choice(["", "", "!r", "!s", "!a"]) + rnd.choice(specs) + "}")
    return ("rf" if raw else "f") + quote + "".join(out) + quote


def test_random_fields_match_cpython():
    rnd = random.Random(701)
    valid = 0
    for _ in range(1500):
        source = _random_fstring(rnd)
        try:
            expected = eval(source, dict(_NAMES))
        except (TypeError, ValueError, SyntaxError) as error:
            with pytest.raises(type(error)):
                run_eval((source, dict(_NAMES)), {})
            with pytest.raises((type(error), ParseError, LexError)):
                parser_tree_as_ast.evaluate(source, dict(_NAMES))
            continue
        assert run_eval((source, dict(_NAMES)), {}) == expected, source
        assert parser_tree_as_ast.evaluate(source, dict(_NAMES)) == expected, source
        valid += 1
    assert valid > 1000


@pytest.mark.parametrize("source", ["f'{a'", "f'{a:>{w}'", "f'{'", "f'{}'", "f'{a!}'", "f'{a!x}'", "f'}'", "f'{a b}'"])
def test_malformed_fields_are_refused(source):
    with pytest.raises(SyntaxError):
        eval(source, dict(_NAMES))
    with pytest.raises(SyntaxError):
        run_eval((source, dict(_NAMES)), {})
    with pytest.raises((ParseError, LexError)):
        parser_tree_as_ast.evaluate(source, dict(_NAMES))


def test_an_unterminated_fstring_names_its_line():
    with pytest.raises(Exception, match=r"m\.py:2: unterminated string"):
        parse_and_lift("x = 1\ny = f'{x} text\nz = 2\n", "m.py", "m")


@pytest.mark.integration
def test_compiled_fields_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    names = "\n".join(f"    {name} = {value!r}" for name, value in _NAMES.items())
    shown = "\n".join(f"    print(ascii({source}))" for source in _EXPRESSIONS)
    program = tmp_path / "fields.py"
    program.write_text(f"def main():\n{names}\n{shown}\n\nmain()\n", encoding="utf-8")
    expected = subprocess.run([sys.executable, str(program)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "fields"
    python_program_compiler(str(program), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout) == (0, expected.stdout), ran.stderr
