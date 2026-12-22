"""Formatting a value of a module outside the compile fails closed."""
from __future__ import annotations

import re

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.owned_ir_validation import verify_ir_text


def _emit(source):
    module = infer_module(parse_and_lift(source, 'format_bridge.py', 'format_bridge'))
    codegen = L1CodeGen(module, emit_cpy_main_exitcode=False, ir_scaffold_mode='off')
    text = str(codegen.generate(module))
    verify_ir_text(text)
    return text


def _body(text):
    match = re.search(r'^define [^\n]*@user_format_bridge_probe\([^\n]*\) \{\n(.*?)^\}',
                      text, re.M | re.S)
    assert match is not None
    return match.group(1)


@pytest.mark.parametrize('expression', [
    'format(make_value())', 'format(make_value(), "")',
    'format(17, make_spec())', 'format(make_value(), make_spec())',
    'f"prefix:{make_value()}:suffix"',
])
def test_format_of_a_foreign_provider_value_stays_native(tmp_path, expression):
    text = _emit('from compatibility_provider import make_value, make_spec\n'
                 'def probe():\n    return ' + expression + '\n')
    (tmp_path / 'probe.ll').write_text(text)
    assert 'strict.nolib.stub' not in text
    assert '%make_' in _body(text)
    assert not re.search(r'\bcall [^\n]*@py_cpy_', text)


def test_format_preserves_unprovided_import_failure(tmp_path):
    text = _emit('''def probe():
    from unavailable_compatibility_provider import make_value
    return format(make_value())
''')
    (tmp_path / 'strict.ll').write_text(text)
    assert '@py_raise' in _body(text)
    assert not re.search(r'\bcall [^\n]*@py_cpy_', text)


def test_original_class_global_name_formatting_source(tmp_path):
    import ast
    import inspect
    from pathlib import Path

    from pcc.frontends.python.codegen.class_gen import ClassLowering

    path = Path(inspect.getsourcefile(ClassLowering))
    original = path.read_text()
    tree = ast.parse(original)
    owner = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                 and node.name == 'ClassLowering')
    method = next(node for node in owner.body if isinstance(node, ast.FunctionDef)
                  and node.name == '_class_global_name')
    # Preserve this original method's exact text and its original imports.
    lines = original.splitlines(keepends=True)
    method_source = ''.join(lines[method.lineno - 1:method.end_lineno])
    source = ('from pcc.frontends.python.codegen.module_name_lowering import module_symbol_suffix\n'
              'from pcc.frontends.python.symbol_names import identifier_symbol\n'
              'class ClassLowering:\n' + method_source)
    module = infer_module(parse_and_lift(source, str(path), 'pcc.frontends.python.codegen.class_gen'))
    codegen = L1CodeGen(module, emit_cpy_main_exitcode=False, ir_scaffold_mode='off')
    text = str(codegen.generate(module))
    verify_ir_text(text)
    (tmp_path / 'original-method.py').write_text(source)
    (tmp_path / 'original-method.ll').write_text(text)
    method_ir = re.search(r'^define [^\n]*@user_pcc_frontends_python_codegen_class_gen_ClassLowering__class_global_name\([^\n]*\) \{\n(.*?)^\}', text, re.M | re.S)
    assert method_ir is not None
    # The program leaves out the compiler modules that provide
    # module_symbol_suffix and identifier_symbol: their import raises where
    # it runs, and the method formats their results as ordinary objects.
    assert 'strict.nolib.stub' not in text
    assert not re.search(r'\bcall [^\n]*@py_cpy_', text)
