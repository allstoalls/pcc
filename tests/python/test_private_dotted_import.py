"""Language Reference 6.2.1 and 7.11. A dotted import binds the package head."""
import json
import subprocess
import sys

import pytest


def test_private_dotted_imports_preserve_order_and_wire_format():
    from pcc.frontends.python.pipeline_ast_wire import (
        _decode_py_ast_wire, _py_ast_from_wire, _py_ast_to_wire, _py_ast_v2_payload,
    )
    from pcc.frontends.python.py_ast import Assign, Import
    from pcc.frontends.python.py_lift import parse_and_lift

    module = parse_and_lift(
        "class _Owner:\n"
        "    def read(self):\n"
        "        import os, __pkg.child, __pkg.child as __leaf, __pkg\n"
        "    def publish(self):\n"
        "        global __pkg\n"
        "        import __pkg.child\n",
        "private.py", "private",
    )
    read, method = module.body[0].body
    first, binding, last = read.body
    assert isinstance(first, Import) and first.names == (("os", None),)
    assert isinstance(binding, Assign) and len(binding.targets) == 1
    assert binding.targets[0].ident == "_Owner__pkg"
    assert binding.value.builtin_callee and binding.value.func.ident == "__import__"
    assert binding.value.args[0].value == "__pkg.child"
    assert last.names == (("__pkg.child", "_Owner__leaf"), ("_Owner__pkg", None))
    assert method.body[0].names == ("_Owner__pkg",)
    assert method.body[1].targets[0].ident == "_Owner__pkg"
    assert _py_ast_from_wire(json.loads(json.dumps(_py_ast_to_wire(module)))) == module
    assert _decode_py_ast_wire(json.dumps(_py_ast_v2_payload(module))) == module


_PROGRAM = """\
class _Owner:
    __import__ = None
    import __pkg.child, __pkg.child as __leaf
    pair = (__pkg.value, __leaf.value)

    def read(self, flag):
        __import__ = None
        if flag:
            import __pkg.child
            return __pkg.child.value
        return 0

    class Child:
        import __pkg.child

print(_Owner.pair)
print(_Owner._Owner__pkg.child is _Owner._Owner__leaf)
print(_Owner().read(True), _Owner().read(False))
print(_Owner.Child._Child__pkg is _Owner._Owner__pkg)
try:
    class Missing:
        import __pkg.missing
except ModuleNotFoundError as exc:
    print(exc.name)
"""


@pytest.mark.integration
def test_private_dotted_imports_match_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    package = tmp_path / "__pkg"
    package.mkdir()
    (package / "__init__.py").write_text("value = 7\n")
    (package / "child.py").write_text("value = 11\n")
    (tmp_path / "_Owner__pkg.py").write_text("raise AssertionError('wrong module')\n")
    source = tmp_path / "app.py"
    source.write_text(_PROGRAM)
    output = tmp_path / "private"

    def execute(*command):
        run = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=30)
        assert (run.returncode, run.stderr) == (0, ""), run.stdout + run.stderr
        return run.stdout

    expected = execute(sys.executable, "-B", str(source))
    assert expected.splitlines() == ["(7, 11)", "True", "11 0", "True", "__pkg.missing"]
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    assert execute(str(output)) == expected
