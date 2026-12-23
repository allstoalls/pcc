"""Runtime helpers imported from the scaffold facade bind real owned code."""
import os
from pathlib import Path
import re
import subprocess

import pytest

from pcc.frontends.python import type_infer
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python_multi
from pcc.frontends.python.py_lift import parse_and_lift


def _encoded(text):
    return "".join("\\%02X" % byte for byte in text.encode("utf-8"))


@pytest.mark.parametrize("mode", ["off", "on"])
def test_ir_compat_helper_without_its_provider_imports_where_it_runs(mode):
    """A module compiled without ``pcc.ir.ir`` imports the helper at run time.

    The scaffold mode binds each helper to that provider's compiled export,
    and a compile holding only this module refused it whole ("IR
    compatibility helper requires compiled provider"). Its import raises
    where it runs instead, as in the default mode and for any import of a
    module the compile does not provide.
    """
    source = (
        "from pcc.ir.compat import add_raw_function_attribute\n\n\n"
        "def mark(function):\n"
        "    add_raw_function_attribute(function, \"noinline\")\n"
    )
    module = type_infer.infer_module(parse_and_lift(source, "helper_user.py", "helper_user"))
    text = str(L1CodeGen(module, ir_scaffold_mode=mode).generate(module))
    # CPython imports the packages first, and the compile has no ``pcc.ir``.
    assert _encoded("pcc.ir\0") in text
    assert re.search(r"\bcall [^\n]*@py_raise_module_not_found\(", text)
    assert "user_pcc_ir_ir_add_raw_function_attribute" not in text


def test_ir_compat_helpers_execute_with_aliases(tmp_path, pcc_runtime_archive):
    repo = Path(__file__).resolve().parents[2]
    source = tmp_path / 'ir_helpers.py'
    source.write_text('''from pcc.ir.compat import ir, add_raw_function_attribute as add_attribute, set_struct_body

def main():
    module = ir.Module(name="helpers")
    integer = ir.IntType(32)
    function = ir.Function(module, ir.FunctionType(integer, []), name="main")
    block = function.append_basic_block("entry")
    builder = ir.IRBuilder(block)
    builder.ret(ir.values.Constant(integer, 42))
    add_attribute(function, "noinline")
    alias = add_attribute
    alias(function, "nounwind")
    text = str(module)
    print("noinline" in text, "nounwind" in text, "ret i32 42" in text)
    context = ir.Context()
    pair = ir.IdentifiedStructType(context, "Pair")
    set_struct_body(pair, (integer, integer), packed=True)
    print(pair.get_declaration())
main()
''', encoding='utf-8')
    binary = tmp_path / 'ir_helpers'
    compile_python_multi([str(repo / 'pcc/ir/ir.py'), str(source)], str(binary),
                         module_names=['pcc.ir.ir', 'ir_helpers'], entry_module='ir_helpers',
                         recursive_stdlib=True, backend='self',
                         runtime_archive=str(pcc_runtime_archive))
    for gc in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15,
                                env=dict(os.environ, PCC_GC_BACKEND=str(gc)))
        assert result.returncode == 0, f'GC{gc}: {result.stderr}'
        assert result.stdout == 'True True True\n%Pair = type <{ i32, i32 }>\n', f'GC{gc}: {result.stdout}'
