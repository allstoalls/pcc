"""Native lambda constructors publish captures and functions before cleanup."""
import re

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module


CASES = {
    'identity': '''def take(*, value, **extras):
    return value
def probe():
    return take(value=lambda x: x)
''',
    'subscript': '''def take(*, value, **extras):
    return value
def probe():
    return take(value=lambda x: x[0])
''',
    'negative': '''def take(*, value, **extras):
    return value
def probe():
    return take(value=lambda x: -x)
''',
    'capture': '''def take(*, value, **extras):
    return value
def probe(kept):
    return take(value=lambda x: (x, kept))
''',
    'indexed_default': '''def take(*, value, **extras):
    return value
def probe(values):
    return take(value=lambda x=values[0]: x)
''',
    'late_default_error': '''def take(*, value, **extras):
    return value
def make():
    return []
def fail():
    raise ValueError('later default')
def probe():
    return take(value=lambda x=make(), y=fail(): x)
''',
    'ordinary_assignment': '''def probe(kept):
    result = lambda x: (x, kept)
    return result
''',
    'direct_return': '''def probe(kept):
    return lambda x: (x, kept)
''',
    'nested_lambda': '''def take(*, value, **extras):
    return value
def probe(kept):
    return take(value=lambda x: (lambda y: (x, y, kept)))
''',
}


def emit(source):
    module = infer_module(parse_and_lift(source, 'lambda_owned.py', 'lambda_owned'))
    codegen = L1CodeGen(module, ir_scaffold_mode='on')
    codegen._prefer_native_callable_values = True
    return str(codegen.generate(module))


def immediate_store(text, callee, named=''):
    """How many results of ``callee`` there are, of those with ``named`` in
    their name; each is stored at once."""
    count = 0
    lines = text.splitlines()
    for index, line in enumerate(lines):
        found = re.search(r'(%[-\w.]+) = call ptr[^\n]*@' + callee + r'\(', line)
        if not found:
            continue
        if named not in found.group(1):
            continue
        following = lines[index + 1].strip()
        assert re.match(r'store ptr ' + re.escape(found.group(1)) + r', ptr %[-\w.]+', following), (line, following)
        count += 1
    return count


# Lambdas without captures whose defaults are constants.
STATIC = {'identity', 'subscript', 'negative'}


@pytest.mark.parametrize('case', CASES)
def test_native_lambda_constructor_publishes_into_its_output_root(case):
    """Assigned lambdas are hoisted to the named-function constructor, others
    are built in place. Both use the same runtime constructors, which read the
    operands from their roots, publish into the output slot and report a
    checked status."""
    text = emit(CASES[case])
    assert re.search(r'\bcall[^\n]*@py_cpy_', text) is None
    prefix = 'function' if case == 'ordinary_assignment' else r'lambda\.native'
    result = r'%' + prefix + r'\.metadata\.result\.operand[-\w.]*'
    captures = r'%' + prefix + r'\.captures\.operand[-\w.]*'
    if case in STATIC:
        constructions = re.findall(
            r'(%[-\w.]+) = call i64 [^\n]*@py_func_new_static_def\([^\n]*ptr ' + result + r'\)', text,
        )
    else:
        constructions = []
        for status, source, output in re.findall(
            r'(%[-\w.]+) = call i64 [^\n]*@py_func_new_signature_slots\(ptr (%[-\w.]+)[^\n]*ptr (%[-\w.]+)\)', text,
        ):
            # An operand root is passed directly, or through an identity alias.
            for value, root in ((source, captures), (output, result)):
                assert (re.fullmatch(root, value)
                        or re.search(re.escape(value) + r' = bitcast ptr ' + root + r' to ptr', text)), value
            constructions.append(status)
        assert immediate_store(text, 'py_tuple_new', 'captures') >= 1
    assert constructions, case
    for status in constructions:
        assert re.search(r'icmp slt i64 ' + re.escape(status) + r', 0', text)
