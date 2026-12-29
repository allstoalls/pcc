"""Side-effect builtin expressions still return an independently owned None."""
import re

import pytest

from tests.python.test_lambda_constructor_roots import emit
from tests.python.test_lambda_adapter_scope_lifetime import check_frames


@pytest.mark.parametrize('operation,runtime', [('setattr', 'py_obj_setattr'), ('delattr', 'py_obj_delattr')])
@pytest.mark.parametrize('context', ['lambda', 'argument', 'default', 'tuple'])
def test_literal_attribute_mutation_publishes_none_before_operand_cleanup(operation, runtime, context):
    expression = operation + '(item, "init"' + (', new_expr)' if operation == 'setattr' else ')')
    if context == 'lambda':
        tail = '    return lambda new_expr: ' + expression + '\n'
    elif context == 'argument':
        tail = '    return take(value=' + expression + ')\n'
    elif context == 'default':
        tail = '    def kept(value=' + expression + '):\n        return value\n    return kept\n'
    else:
        tail = '    return (' + expression + ',)\n'
    text = emit('def take(*, value, **extras):\n    return value\ndef probe(item, new_expr):\n' + tail)
    callee = re.search(r'^define[^\n]*@(user_lambda_owned__native_lambda_\d+|user_lambda_owned_probe)\([^\n]*\).*?^}', text, re.M | re.S)
    bodies = re.findall(r'^define[^\n]*\([^\n]*\).*?^}', text, re.M | re.S)
    body = next(body for body in bodies if re.search(r'\bcall[^\n]*@'+runtime+r'\(', body))
    mutation = re.search(r'\bcall[^\n]*@'+runtime+r'\(', body)
    assert mutation is not None
    retain = re.search(r'(%[-\w.]+) = call ptr[^\n]*@pcc_gc_retain\(ptr %none[^\n]*\n([^\n]+)', body)
    assert retain is not None
    assert 'store ptr ' + retain.group(1) in retain.group(2)
    assert mutation.start() < retain.start()
    after = body[retain.end():]
    assert re.search(r'\bcall[^\n]*@pcc_gc_store_root\(ptr [^,]+, ptr null\)', after)
    # One collector: no address lease is taken (item 2 (d)).
    assert not re.search(r'\bcall[^\n]*@pcc_gc_foreign_lease_(?:acquire|release)\(', body)
    if context == 'lambda':
        check_frames(body)


def test_original_setter_lambda_tuple_shape_has_owned_none_return():
    text = emit('''def extract(item):
    return item.name, item.init, lambda new_expr: setattr(item, "init", new_expr)
''')
    body = re.search(r'^define[^\n]*@user_lambda_owned__native_lambda_\d+\([^\n]*\).*?^}', text, re.M | re.S)
    assert body is not None
    assert re.search(r'\bcall[^\n]*@py_obj_setattr\(', body.group(0))
    assert re.search(r'\bcall[^\n]*@pcc_gc_retain\(ptr %none', body.group(0))
    check_frames(body.group(0))


def test_mutation_statements_read_stable_inputs_and_discard_only_their_own_none():
    text = emit('''def probe(item, value):
    object.__setattr__(item, "field", value)
    setattr(item, "extra", value)
    delattr(item, "extra")
    return value

def nested(item, value):
    setattr(item, "outer", setattr(item, "inner", value))
    return item
''')

    def body(name):
        return re.search(r'^define [^\n]*@user_lambda_owned_' + name + r'\(.*?^}', text, re.M | re.S)[0]

    plain = body('probe')
    for runtime in ('py_obj_generic_set_declared_field', 'py_obj_setattr', 'py_obj_delattr'):
        assert plain.count('@' + runtime + '(') == 1
    assert '@pcc_gc_root_copy' not in plain
    assert '@pcc_gc_retain(ptr %none' not in plain
    assert 'attribute.mutation.result' not in plain
    nested = body('nested')
    assert nested.count('@py_obj_setattr(') == 2
    inner_result = nested.index('@pcc_gc_retain(ptr %none')
    assert nested.index('@py_obj_setattr(') < inner_result < nested.rindex('@py_obj_setattr(')
    check_frames(plain)
    check_frames(nested)


def test_object_setattr_keeps_dynamic_names_out_of_the_field_cache():
    text = emit('''def probe(item, name, value):
    object.__setattr__(item, name, value)
    return object.__setattr__(item, "field", value)
''')
    body = re.search(r'^define [^\n]*@user_lambda_owned_probe\(.*?^}', text, re.M | re.S)[0]
    assert body.count('@py_obj_generic_setattr(') == 1
    assert body.count('@py_obj_generic_set_declared_field(') == 1
    assert body.index('@py_builtin_attr_name_text(') < body.index('@py_obj_generic_setattr(')
    check_frames(body)


def test_mutation_statement_captures_target_before_value_rebinds_it():
    text = emit('''def probe(item, other):
    initial = item
    setattr(initial, "field", (initial := other))
    return initial
''')
    body = re.search(r'^define [^\n]*@user_lambda_owned_probe\(.*?^}', text, re.M | re.S)[0]
    capture = re.search(r'@pcc_gc_root_copy_local\(ptr %attribute.mutation.target[^,]+, ptr %initial.addr', body)
    assert capture is not None
    assert capture.start() < body.index('walrus.binding') < body.index('@py_obj_setattr(')
    check_frames(body)
