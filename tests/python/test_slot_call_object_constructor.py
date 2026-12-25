"""Canonical object construction and its native base/subclass boundaries."""
import ast
from pathlib import Path
import re
import textwrap

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.test_foreign_address_leases import _functions
from tests.python.test_shared_call_binding import _emit
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime

RUNTIME = Path(__file__).resolve().parents[2] / 'pcc/runtime/py'


@pytest.mark.parametrize('body', (
    '    return object()\n',
    '    return [object()]\n',
    '    return (object(),)\n',
    '    return take(value=object())\n',
    '    def nested(value=object()):\n        return value\n    return nested()\n',
    '    return take(value=object().__class__)\n',
))
def test_object_constructor_publishes_actual_new_result_before_cleanup(body):
    text = _emit('def take(*, value, **extras):\n    return value\ndef probe():\n' + body)
    assert 'object.sentinel' not in text
    assert '@py_builtin_type_for_tag(i64 -1)' in text
    assert re.search(r'(%[^ ]+) = call [^\n]*@py_instance_new\([^\n]*\)\n\s+store ptr \1, ptr ', text)
    assert '@pcc_gc_foreign_lease_acquire(' in text


def test_canonical_object_class_is_slots_only_before_publication():
    cls = object()
    events = []
    globals_ = {}
    ns = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    ns.update(null=lambda: None, cstr=lambda value: value,
              ptr_is_null=lambda value: int(value is None),
              global_load_ptr=lambda name: globals_.get(name),
              global_store_ptr=lambda name, value: (events.append('publish'), globals_.__setitem__(name, value)),
              py_subs_object_root=lambda: events.append('root') or cls,
              atomic_rmw_i32=lambda op, value, offset, bits, order: events.append(('slots', value, offset, bits)),
              py_incref=lambda value: events.append(('retain', value)))
    _functions(RUNTIME / 'py_obj_ops_dispatch.py', {'_builtin_type_class_for_tag', '_return_builtin_type'}, ns)
    assert ns['_builtin_type_class_for_tag'](-1) is cls
    assert events == ['root', ('slots', cls, abi.PYOBJECTHEADER_FLAGS_OFFSET, abi.PY_FLAG_CLASS_SLOTS_ONLY),
                      'publish', ('retain', cls)]
    assert ns['_builtin_type_class_for_tag'](-1) is cls
    assert events[-1] == ('retain', cls) and events.count('root') == 1


@pytest.mark.parametrize('kind,refused', (
    ('int', True), ('text', True), ('base', True), ('subclass', False), ('extension', False), ('function', False),
    ('slot wrapper', True), ('method-wrapper', True), ('method descriptor', True),
))
def test_weakref_asks_the_class_of_an_instance_only(kind, refused):
    target, base, child = 1000, 2000, 3000
    # What py_func_type_tag says about the kinds of functions.
    functions = {'function': abi.PY_TYPE_FUNC, 'slot wrapper': -7, 'method-wrapper': -8, 'method descriptor': -9}
    tag = {'text': abi.PY_TYPE_STR, 'extension': 65536}.get(kind, abi.PY_TYPE_USER_CLASS_START)
    if kind in functions:
        tag = abi.PY_TYPE_FUNC
    asked, refusals = [], []
    ns = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    ns.update(load_i32=lambda value, offset: tag, is_tagged_int=lambda value: int(kind == 'int'),
              pcc_capi_is_cext_type_tag=lambda value: int(value >= 65536),
              pcc_gc_load_ptr=lambda owner, slot: child if kind == 'subclass' else base,
              ptr_add=lambda value, offset: value + offset, py_err_occurred=lambda: 0,
              py_func_type_tag=lambda value: functions[kind],
              py_class_takes_weakrefs=lambda cls: asked.append(cls) or int(cls == child),
              _weakref_refuse=refusals.append)
    _functions(RUNTIME / 'py_weakref.py', {'_weakref_target_refused'}, ns)
    assert ns['_weakref_target_refused'](target) == int(refused)
    assert refusals == [target] * refused
    assert asked == {'base': [base], 'subclass': [child]}.get(kind, [])


PROGRAM = textwrap.dedent('''\
    import gc
    import weakref
    class Child(object):
        pass
    def take(*, value, **extras):
        gc.collect()
        return value
    def main():
        first = object()
        second = object()
        assert first is not second
        assert type(first) is object
        assert bool(first)
        assert hash(first) == hash(first)
        assert take(value=first) is first
        assert type(take(value=object())) is object
        def saved(value=object()):
            gc.collect()
            return value
        assert saved() is saved()
        assert type(saved()) is object
        try:
            first.field = 1
        except AttributeError:
            pass
        else:
            raise AssertionError('base object accepted an attribute')
        try:
            first.__dict__
        except AttributeError:
            pass
        else:
            raise AssertionError('base object exposed an instance dict')
        try:
            weakref.ref(first)
        except TypeError:
            pass
        else:
            raise AssertionError('base object accepted a weak reference')
        child = Child()
        child.field = first
        assert child.field is first
        reference = weakref.ref(child)
        assert reference() is child
        del child
        gc.collect()
        assert reference() is None
        print('CANONICAL_OBJECT_OK')
    main()
''')


@pytest.mark.integration
@pytest.mark.parametrize('python_program_compiler', ('pcc0', 'pcc1'), indirect=True)
def test_canonical_object_native_five_gc(python_program_compiler, request,
                                       explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params['python_program_compiler']
    assert_owned_program(PROGRAM, 'CANONICAL_OBJECT_OK\n', tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime,
                         capfd, provenance_probe='2')
    assert (tmp_path / 'compiler-wrapper.stderr').read_text() == ''
