"""User-defined replace names must not select the dataclasses helper."""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python


PROGRAM = """def replace(value):
    return value + 10


def _replace(value):
    return value + 20


def main():
    print(replace(1), _replace(3))

main()
"""


def test_replace_resolves_user_definitions(tmp_path, pcc_runtime_archive):
    source = tmp_path / "replace_names.py"
    source.write_text(PROGRAM)
    reference = subprocess.run([sys.executable, str(source)], capture_output=True,
                               text=True, timeout=15)
    assert (reference.returncode, reference.stdout, reference.stderr) == (0, "11 23\n", "")
    output = tmp_path / "replace_names"
    compile_python(str(source), str(output), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=15,
                            env={"PATH": "/nonexistent"})
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")


# A recursive template shape transform used by the C++ frontend passes a
# function through a generator inside an unpacked tuple. Python execution
# model, section 4.2.2: the nearest enclosing binding determines its value.
CAPTURES = '''from dataclasses import dataclass, replace as _replace


@dataclass
class Item:
    value: int


def unique(parameter):
    return ('unique', *parameter[1:])


def transform(shape, replace=unique):
    if shape[0] == 'parameter':
        return replace(shape)
    if shape[0] in ('array', 'template'):
        return (shape[0], *(transform(part, replace) for part in shape[1:]))
    return (shape[0], transform(shape[1], replace))


def make(_replace):
    def inner(x):
        return _replace(x)
    return inner


def increment(x):
    return x + 1


def main():
    tag = ('parameter', 2)
    print(transform(('template', ('array', tag), tag)))
    print(transform(('array', tag), lambda v: ('custom', v[1])))
    print(make(increment)(41))
    print(_replace(Item(0), value=7).value)
    try:
        replace(Item(3))
    except NameError as exc:
        print(type(exc).__name__)


main()
'''


@pytest.mark.parametrize("name", ["replace", "_replace"])
def test_shadowed_alias_is_a_free_name(name):
    from pcc.frontends.python.codegen.hoist_free_names import compute_free_names
    from pcc.frontends.python.py_lift import parse_and_lift

    body = f"def inner():\n    return {name}(1)\n"
    inner = parse_and_lift(body, "binding.py", "binding").body[0]
    for outer, expected in [((name,), (name,)), ((), ())]:
        free = compute_free_names(inner, (), None, outer, (name,), lambda unused: (), {}, False, {})
        assert tuple(free) == expected


def test_replace_captures_and_real_imports(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "captures.py"
    source.write_text(CAPTURES)
    reference = subprocess.run([sys.executable, "-I", str(source)], check=True, capture_output=True,
                               text=True, timeout=15)
    assert reference.stdout.endswith("42\n7\nNameError\n")
    output = tmp_path / ("captures.exe" if sys.platform == "win32" else "captures")
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=20, env={"PATH": "/nonexistent"})
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, reference.stdout, ""), ran
