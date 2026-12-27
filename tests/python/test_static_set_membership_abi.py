"""The static membership call passes the table address, count and needle."""
import ast
import inspect
import re
import subprocess
import sys

import pytest

PROGRAM = '''
def contains_number(value):
    return value in {1, 3, 7}

def excludes_text(value):
    return value not in {"alpha", "beta"}

def main():
    for v in (1, 2, 7, None, True):
        print(contains_number(v))
    for v in ("alpha", "".join(["be", "ta"]), "gamma", None):
        print(excludes_text(v))

main()
'''


def test_fixed_membership_abi_uses_no_starred_argument_display():
    # The native bootstrap compiled the previous argument display as a
    # lookup of a name '*'. This particular runtime ABI has exactly three
    # arguments, so it never needs iterable expansion within the compiler.
    from pcc.frontends.python.codegen import compare_membership_lowering

    tree = ast.parse(inspect.getsource(compare_membership_lowering))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and node.args and isinstance(node.args[0], ast.Subscript)
             and isinstance(node.args[0].slice, ast.Constant)
             and node.args[0].slice.value == "py_static_set_contains"]
    call, = calls
    arguments = call.args[1]
    assert isinstance(arguments, ast.List)
    assert len(arguments.elts) == 3
    assert not any(isinstance(value, ast.Starred) for value in arguments.elts)


def test_static_set_calls_have_three_fixed_abi_operands(tmp_path, host_compiler, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "membership.py"
    source.write_text(PROGRAM)
    output = tmp_path / "membership.ll"
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on",
                   emit_llvm_only=True)
    text = output.read_text()
    calls = re.findall(r"call i64 (?:\(ptr, i64, ptr\) )?@py_static_set_contains\(([^\n]+)\)", text)
    assert len(calls) == 2
    for operands, count in zip(calls, (3, 2)):
        pieces = operands.split(", ")
        assert len(pieces) == 3
        assert pieces[0].startswith("ptr ")
        assert pieces[1] == "i64 " + str(count)
        assert pieces[2].startswith("ptr ")


@pytest.mark.integration
def test_static_set_membership_fixed_abi_executes(tmp_path, pcc_runtime_archive,
                                                 python_program_compiler):
    source = tmp_path / "membership.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=10)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "membership"
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")
