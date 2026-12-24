"""Execute the dict/list bound-method runtime bodies at collection points and failures."""
from __future__ import annotations

import pytest

from test_percent_format_owners import ABI, Handle
from test_stored_list_append_owners import BoundListMemory


KEYS = 2
GET = 1
REVERSE = 26


class BoundMethodMemory(BoundListMemory):
    # Property descriptors share the same name dispatcher and registry.
    CONSTANT_PREFIX = ('_BOUND_METHOD_', '_PROPERTY_')
    FUNCTION_PREFIXES = ('_bound_method_', '_py_bound_method')
    OWNED_SLOTS = 8

    def load(self, base, offset=0):
        # The entry reads its operation code straight from the rooted tuple.
        if isinstance(base, Handle):
            return self.current(self.object(base)['children'][(offset - 24) // 8])
        return super().load(base, offset)

    def environment(self):
        env = super().environment()
        def reverse(receiver):
            self.park()
            if self.failure == 'reverse':
                self.pending = 'reverse-error'
                return
            self.object(receiver)['children'].reverse()
        def keys(receiver):
            self.park()
            if self.failure == 'keys':
                self.pending = 'keys-error'
                return None
            return self.new(ABI['PY_TYPE_LIST'], sorted(self.object(receiver)['data']),
                            'keys', pending=True)
        env.update(py_int_value_i64=lambda value: self.object(value)['data'],
                   unsigned_div_i64=lambda left, right: left // right,
                   _cstr_append=lambda buffer, at, text: at,
                   py_list_reverse=reverse, py_dict_view_new=lambda receiver, kind: keys(receiver))
        return env


def test_bound_method_registry_keeps_property_and_bytearray_names_distinct():
    model = BoundMethodMemory(relocate=False)
    ns = model.env
    ns.update(cstr=lambda text: text, strcmp=lambda a, b: (a > b) - (a < b))
    operation = ns['_bound_method_operation'](ABI['PY_TYPE_BYTEARRAY'], 'pop')
    assert operation != 0 and ns['_bound_method_name'](operation) == 'pop'
    assert ns['_bound_method_operation'](ABI['PY_TYPE_BYTES'], 'pop') == 0
    properties = {
        '_PROPERTY_SET': '__set__', '_PROPERTY_DELETE': '__delete__',
        '_PROPERTY_GETTER': 'getter', '_PROPERTY_SETTER': 'setter',
        '_PROPERTY_DELETER': 'deleter',
    }
    codes = [ns[key] for key in properties]
    assert len(set(codes + [operation, ns['_BOUND_METHOD_FUNCTION_GET']])) == 7
    for key, name in properties.items():
        assert ns['_bound_method_name'](ns[key]) == name


def _call(model, receiver, operation, *arguments):
    code = model.new(ABI['PY_TYPE_INT'], operation, 'code')
    captures = model.new(ABI['PY_TYPE_TUPLE'], None, children=[receiver, code])
    args = model.new(ABI['PY_TYPE_TUPLE'], None, children=list(arguments))
    baseline = {identity: obj['refs'] for identity, obj in model.objects.items()}
    return model.env['_py_bound_method_entry'](captures, args), baseline


@pytest.mark.parametrize('relocate', (False, True))
@pytest.mark.parametrize('kind,mode', (
    (0, 'bind'), (0, 'class'), (2, 'bind'), (2, 'class'),
    (0, 'both-none'), (2, 'both-none'), (0, 'omitted-none'),
))
def test_descriptor_get_retains_function_or_method(relocate, kind, mode):
    model = BoundMethodMemory(relocate=relocate)
    fn = model.new(ABI['PY_TYPE_FUNC'], kind)
    instance = model.new(ABI['PY_TYPE_INSTANCE'], 'receiver')
    owner = model.new(ABI['PY_TYPE_CLASS'], 'class')
    none = model.globals['py_None']
    inputs = {'bind': (instance,), 'class': (none, owner),
              'both-none': (none, none), 'omitted-none': (none,)}
    def bind(function, obj, name):
        model.park()
        return model.new(ABI['PY_TYPE_FUNC'], 2, 'method', (function, obj), pending=True)
    model.env.update(py_func_kind=lambda obj: model.object(obj)['data'], py_instance_bind_method=bind)
    result, baseline = _call(model, fn, model.env['_BOUND_METHOD_FUNCTION_GET'], *inputs[mode])
    if mode.endswith('none'):
        assert result is None and model.pending == 'error-3'
    elif kind == 2 or mode == 'class':
        assert result.identity == fn.identity and model.pending is None
    else:
        assert model.object(result)['children'] == [fn.identity, instance.identity]
        assert model.pending is None
    model.check(result, baseline)


@pytest.mark.parametrize('failure,lease_failure,error', (
    ('method', None, 'method-error'), ('item-1', None, 'item-error'),
    ('item-2', None, 'item-error'), ('item-3', None, 'item-error'),
    (None, 'method', 'lease-error'), (None, 'input', 'lease-error'),
))
def test_descriptor_get_failure_releases_acquired_owners(failure, lease_failure, error):
    model = BoundMethodMemory(relocate=True, failure=failure, lease_failure=lease_failure)
    fn = model.new(ABI['PY_TYPE_FUNC'], 0)
    instance = model.new(ABI['PY_TYPE_INSTANCE'], 'receiver')
    def bind(function, obj, name):
        model.park()
        return model.new(ABI['PY_TYPE_FUNC'], 2, 'method', (function, obj), pending=True)
    model.env.update(py_func_kind=lambda obj: model.object(obj)['data'], py_instance_bind_method=bind)
    result, baseline = _call(model, fn, model.env['_BOUND_METHOD_FUNCTION_GET'],
                             instance, model.globals['py_None'])
    assert result is None and model.pending == error
    model.check(result, baseline)


@pytest.mark.parametrize('relocate', (False, True))
@pytest.mark.parametrize('failure', (None, 'reverse'))
def test_void_method_returns_none_and_releases_every_owner(relocate, failure):
    model = BoundMethodMemory(relocate=relocate, failure=failure)
    first = model.new(ABI['PY_TYPE_INSTANCE'], 'first')
    second = model.new(ABI['PY_TYPE_INSTANCE'], 'second')
    receiver = model.new(ABI['PY_TYPE_LIST'], None, children=[first, second])
    result, baseline = _call(model, receiver, REVERSE)
    if failure is None:
        assert result.identity == model.globals['py_None'].identity
        assert model.objects[receiver.identity]['children'] == [second.identity, first.identity]
        assert model.pending is None
    else:
        assert result is None and model.pending == 'reverse-error'
    model.check(result, baseline)


@pytest.mark.parametrize('relocate', (False, True))
@pytest.mark.parametrize('failure', (None, 'keys'))
def test_new_result_is_published_through_the_result_slot(relocate, failure):
    model = BoundMethodMemory(relocate=relocate, failure=failure)
    receiver = model.new(ABI['PY_TYPE_DICT'], {'b': None, 'a': None})
    result, baseline = _call(model, receiver, KEYS)
    if failure is None:
        assert model.object(result)['data'] == ['a', 'b']
        assert model.pending is None
    else:
        assert result is None and model.pending == 'keys-error'
    model.check(result, baseline)


@pytest.mark.parametrize('relocate', (False, True))
@pytest.mark.parametrize('present', (False, True))
@pytest.mark.parametrize('explicit_default', (False, True))
def test_get_roots_key_and_default_for_the_slot_entry(relocate, present, explicit_default):
    model = BoundMethodMemory(relocate=relocate)
    value = model.new(ABI['PY_TYPE_INSTANCE'], 'value')
    receiver = model.new(ABI['PY_TYPE_DICT'], {'k': value.identity} if present else {})
    key = model.new(ABI['PY_TYPE_STR'], 'k')
    default = model.new(ABI['PY_TYPE_INSTANCE'], 'default')
    arguments = (key, default) if explicit_default else (key,)
    result, baseline = _call(model, receiver, GET, *arguments)
    if present:
        expected = value
    elif explicit_default:
        expected = default
    else:
        expected = model.globals['py_None']
    assert result.identity == expected.identity and model.pending is None
    model.check(result, baseline)


@pytest.mark.parametrize('count', (1, 2))
def test_wrong_arity_raises_without_touching_the_receiver(count):
    model = BoundMethodMemory()
    receiver = model.new(ABI['PY_TYPE_DICT'], {'a': None})
    extra = model.new(ABI['PY_TYPE_INSTANCE'], 'extra')
    result, baseline = _call(model, receiver, KEYS, *([extra] * count))
    assert result is None and model.pending == 'error-3'
    model.check(result, baseline)


@pytest.mark.parametrize('failure', ('item-1', 'item-2'))
def test_argument_copy_failure_releases_acquired_owners(failure):
    model = BoundMethodMemory(failure=failure)
    receiver = model.new(ABI['PY_TYPE_DICT'], {})
    key = model.new(ABI['PY_TYPE_STR'], 'k')
    default = model.new(ABI['PY_TYPE_INSTANCE'], 'default')
    result, baseline = _call(model, receiver, GET, key, default)
    assert result is None and model.pending == 'item-error'
    model.check(result, baseline)


@pytest.mark.parametrize('copy_failure', (1, 2))
def test_input_copy_failure_releases_only_acquired_owners(copy_failure):
    model = BoundMethodMemory(copy_failure=copy_failure)
    receiver = model.new(ABI['PY_TYPE_LIST'], None, children=[])
    result, baseline = _call(model, receiver, REVERSE)
    assert result is None and model.pending == 'copy-error'
    model.check(result, baseline)
