"""getattr owns every operand/result and preserves only-AttributeError defaults."""
from __future__ import annotations

import re
import textwrap

import pytest

from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)
from tests.python.test_shared_call_binding import _emit as _emit_unchecked, _function
from tests.owned_ir_validation import verify_ir_text
from tests.python.test_slot_call_subscript_producers import _assert_immediate_publication


def _emit(source):
    text = _emit_unchecked(source)
    verify_ir_text(text)
    return text


@pytest.mark.parametrize('site', ('assignment', 'return', 'argument', 'default', 'discarded', 'later-error'))
@pytest.mark.parametrize('name', ("'value'", 'name'))
@pytest.mark.parametrize('defaulted', (False, True))
def test_getattr_result_reaches_owned_context(site, name, defaulted):
    expression = 'getattr(receiver, ' + name + (', fallback)' if defaulted else ')')
    body = {
        'assignment': '    value = ' + expression + '\n    return value\n',
        'return': '    return ' + expression + '\n',
        'argument': '    return take(value=' + expression + ')\n',
        'default': '    def selected(value=' + expression + '):\n        return value\n    return selected()\n',
        'discarded': '    ' + expression + '\n',
        'later-error': '    return take(value=' + expression + ', later=fail())\n',
    }[site]
    text = _emit('def take(*, value, later=None, **extras):\n    return value\n'
                 'def fail():\n    raise ValueError("later")\n'
                 'def probe(receiver, name, fallback):\n' + body)
    _assert_immediate_publication(text, 'py_obj_getattr_with_default' if defaulted else 'py_obj_getattr')
    assert 'strict.nolib.stub' not in text
    assert '@py_obj_getattr_maybe(' not in _function(text)
    assert ('@py_obj_getattr_with_default(' in _function(text)) == defaulted
    assert '@py_tls_exc_swap_slot(' in _function(text)
    assert 'getattr.invalid_result' in _function(text)
    if defaulted:
        assert '@py_exc_matches(' in _function(text)
        assert 'getattr.propagate' in _function(text)
    if name == 'name':
        # One collector: no address lease is taken (item 2 (d)).
        assert 'getattr.name.lease' not in _function(text)
        assert 'getattr.name.release' not in _function(text)


def test_getattr_dynamic_name_validation_follows_all_argument_evaluation():
    body = _function(_emit('''
class Name:
    def __str__(self):
        raise AssertionError('name coerced')
def receiver():
    return object()
def name():
    return Name()
def default():
    return []
def probe():
    return getattr(receiver(), name(), default())
'''))
    calls = [re.search(r'call [^\n]*@user_binding_' + symbol + r'\(', body) for symbol in ('receiver', 'name', 'default')]
    assert all(calls)
    assert calls[0].start() < calls[1].start() < calls[2].start()
    validation = body.index('@py_builtin_attr_name_text(')
    assert calls[2].start() < validation < body.index('@py_obj_getattr_with_default(')
    assert '@py_err_occurred(' in body[validation:body.index('@py_obj_getattr_with_default(')]


@pytest.mark.parametrize('defaulted', (False, True))
def test_getattr_null_without_exception_has_a_separate_contract_error(defaulted):
    suffix = ', fallback)' if defaulted else ')'
    body = _function(_emit('def probe(receiver, fallback):\n'
                           + "    return getattr(receiver, 'value'" + suffix + '\n'))
    assert ('@py_obj_getattr_with_default(' in body) == defaulted
    assert ('@py_obj_getattr(' in body) == (not defaulted)
    assert '@py_obj_getattr_maybe(' not in body
    present = re.search(r'^getattr\.present[^:]*:\n(.*?)(?=^[^ \n][^\n]*:|^})', body, re.M | re.S)
    invalid = re.search(r'^getattr\.invalid_result[^:]*:\n(.*?)(?=^[^ \n][^\n]*:|^})', body, re.M | re.S)
    assert present and invalid
    assert 'icmp eq ptr ' in present.group(1) and ', null' in present.group(1)
    assert 'label %getattr.invalid_result' in present.group(1)
    assert '@py_exc_new(i64 7,' in invalid.group(1)  # RuntimeError, not a miss/default.
    assert '@py_raise(' in invalid.group(1)
    assert 'label %call.slot.cleanup' in invalid.group(1)
    if defaulted:
        propagate = re.search(r'^getattr\.propagate[^:]*:\n(.*?)(?=^[^ \n][^\n]*:|^})', body, re.M | re.S)
        assert propagate and '@py_tls_exc_swap_slot(' in propagate.group(1)
        assert 'label %call.slot.cleanup' in propagate.group(1)
        assert '@py_exc_matches(' in body


PROGRAMS = {}
exception_prelude = '''import gc
class CustomMissing(AttributeError):
    pass
class Receiver:
    def __getattribute__(self, name):
        gc.collect()
        if name == 'missing':
            raise AttributeError('missing')
        if name == 'missing_subclass':
            raise CustomMissing('missing')
        if name == 'value':
            return None
        raise ValueError('lookup failed')
def dynamic_name():
    return ''.join(('er', 'ror'))
def take(*, value, later=None, **extras):
    return value
def later():
    raise AssertionError('later operand evaluated')
'''
functions = []
for arity in (2, 3):
    expression = "getattr(Receiver(), dynamic_name()" + (", object())" if arity == 3 else ')')
    sites = {
        'assignment': 'value = ' + expression,
        'return': 'return ' + expression,
        'argument': 'take(value=' + expression + ')',
        'default': 'def selected(value=' + expression + '):\n    return value',
        'discarded': expression,
        'later': 'take(value=' + expression + ', later=later())',
    }
    for site, statement in sites.items():
        name = 'probe_' + str(arity) + '_' + site
        functions.append('def ' + name + '():\n    try:\n'
                         + textwrap.indent(statement, '        ') + '\n'
                         + "    except ValueError as error:\n        assert str(error) == 'lookup failed'\n        return 'caught'\n"
                         + "    else:\n        raise AssertionError('lookup exception lost')\n")
PROGRAMS['exceptions'] = exception_prelude + '\n'.join(functions) + '''
def main():
''' + ''.join('    assert probe_' + str(arity) + '_' + site + "() == 'caught'\n" for arity in (2, 3) for site in ('assignment', 'return', 'argument', 'default', 'discarded', 'later')) + '''    fallback = object()
    assert getattr(Receiver(), 'missing', fallback) is fallback
    assert getattr(Receiver(), 'missing', None) is None
    assert getattr(Receiver(), 'missing_subclass', fallback) is fallback
    assert getattr(Receiver(), 'value', fallback) is None
    try:
        getattr(Receiver(), 'missing')
    except AttributeError:
        pass
    else:
        raise AssertionError('two-argument miss suppressed')
    print('GETATTR_EXCEPTIONS_OK')
main()
'''

PROGRAMS['ownership'] = '''import gc
retired = []
class Token:
    def __init__(self, tag):
        self.tag = tag
    def __del__(self):
        retired.append(self.tag)
        gc.collect()
        try:
            raise RuntimeError('cleanup-local error')
        except RuntimeError:
            pass
class Receiver:
    def __getattribute__(self, name):
        gc.collect()
        if name == 'value':
            return Token('value')
        if name == 'alias':
            return self
        if name == 'missing':
            raise AttributeError(name)
        raise ValueError('lookup failed')
    def __del__(self):
        retired.append('receiver')
        gc.collect()
def name():
    gc.collect()
    return ''.join(('val', 'ue'))
def take(*, value, later=None, **extras):
    gc.collect()
    return value
def fail():
    gc.collect()
    raise ValueError('later failed')
def returned():
    return getattr(Receiver(), name())
def main():
    value = getattr(Receiver(), name(), Token('unused'))
    gc.collect()
    assert retired.count('receiver') == 1
    assert retired.count('unused') == 1
    assert retired.count('value') == 0
    value = None
    gc.collect()
    assert retired.count('value') == 1
    value = returned()
    assert value.tag == 'value'
    value = None
    gc.collect()
    assert retired.count('value') == 2
    value = take(value=getattr(Receiver(), name()))
    assert value.tag == 'value'
    value = None
    gc.collect()
    assert retired.count('value') == 3
    getattr(Receiver(), name())
    gc.collect()
    assert retired.count('value') == 4
    try:
        take(value=getattr(Receiver(), name()), later=fail())
    except ValueError as error:
        assert str(error) == 'later failed'
    else:
        raise AssertionError('later exception lost')
    gc.collect()
    assert retired.count('value') == 5
    def selected(value=getattr(Receiver(), name())):
        return value
    gc.collect()
    assert retired.count('value') == 5
    held = selected()
    assert held.tag == 'value'
    held = None
    selected = None
    gc.collect()
    assert retired.count('value') == 6
    try:
        getattr(Receiver(), 'error', Token('failed-default'))
    except ValueError as error:
        assert str(error) == 'lookup failed'
    else:
        raise AssertionError('lookup exception lost during cleanup')
    gc.collect()
    assert retired.count('failed-default') == 1
    fallback = Token('fallback')
    value = getattr(Receiver(), 'missing', fallback)
    assert value is fallback
    value = None
    fallback = None
    gc.collect()
    assert retired.count('fallback') == 1
    receiver = Receiver()
    assert getattr(receiver, 'alias', receiver) is receiver
    receiver = None
    gc.collect()
    print('GETATTR_OWNERSHIP_OK')
main()
'''

PROGRAMS['validation-order'] = '''import gc
events = []
class Receiver:
    def __getattribute__(self, name):
        events.append('lookup')
        return None
class InvalidName:
    def __str__(self):
        events.append('coercion')
        return 'value'
def receiver():
    events.append('receiver')
    return Receiver()
def name():
    events.append('name')
    return InvalidName()
def default():
    events.append('default')
    gc.collect()
    return object()
def failed_default():
    events.append('default')
    raise ValueError('default failed')
def main():
    try:
        getattr(receiver(), name(), default())
    except TypeError:
        pass
    else:
        raise AssertionError('invalid name accepted')
    assert events == ['receiver', 'name', 'default']
    events.clear()
    try:
        getattr(receiver(), name(), failed_default())
    except ValueError as error:
        assert str(error) == 'default failed'
    else:
        raise AssertionError('name validation ran before default')
    assert events == ['receiver', 'name', 'default']
    events.clear()
    try:
        getattr(receiver(), name())
    except TypeError:
        pass
    else:
        raise AssertionError('invalid two-argument name accepted')
    assert events == ['receiver', 'name']
    print('GETATTR_VALIDATION_ORDER_OK')
main()
'''

PROGRAMS['str-subclass'] = '''import gc
class Name(str):
    def __str__(self):
        raise AssertionError("unexpected string conversion")
class Receiver:
    @property
    def marker(self):
        gc.collect()
        return self
def main():
    obj = Receiver()
    token = object()
    name = Name("extra")
    setattr(obj, name, token)
    assert getattr(obj, name) is token
    assert getattr(obj, Name("marker"), None) is obj
    assert hasattr(obj, Name("extra"))
    delattr(obj, Name("extra"))
    assert getattr(obj, name, token) is token
    assert not hasattr(obj, name)
    events = []
    try:
        setattr(obj, 77, events.append(1))
    except TypeError as error:
        assert str(error) == "attribute name must be string, not 'int'"
    else:
        raise AssertionError("accepted integer name")
    assert events == [1]
    print("GETATTR_STR_SUBCLASS_OK")
main()
'''

EXPECTED = {
    'str-subclass': 'GETATTR_STR_SUBCLASS_OK\n',
    'exceptions': 'GETATTR_EXCEPTIONS_OK\n',
    'ownership': 'GETATTR_OWNERSHIP_OK\n',
    'validation-order': 'GETATTR_VALIDATION_ORDER_OK\n',
}


@pytest.mark.parametrize('case', tuple(PROGRAMS))
def test_getattr_program_reference(case, tmp_path):
    assert_reference_program(PROGRAMS[case], EXPECTED[case], tmp_path)


@pytest.mark.parametrize('case', tuple(PROGRAMS))
def test_getattr_program_compiles_without_stub(case):
    assert 'strict.nolib.stub' not in _emit(PROGRAMS[case])


@pytest.mark.integration
@pytest.mark.parametrize('case', tuple(PROGRAMS))
@pytest.mark.parametrize('python_program_compiler', ('pcc0', 'pcc1'), indirect=True)
def test_getattr_owners_native_five_gc(
    case, python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params['python_program_compiler']
    assert_owned_program(PROGRAMS[case], EXPECTED[case], tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime,
                         capfd, provenance_probe='2')
    assert (tmp_path / 'compiler-wrapper.stderr').read_text() == ''


OPTIONAL_MISS_PROGRAM = """import gc

class Plain:
    def __init__(self):
        self.value = 7

class Miss(AttributeError):
    pass

class Custom:
    @property
    def attr(self):
        raise Miss("descriptor miss")

    def __getattr__(self, name):
        if name == "error":
            raise ValueError("real error")
        raise AttributeError(name)

def probe(obj, name, fallback):
    return getattr(obj, name, fallback)

marker = object()
for obj in (Plain(), Plain, [], {}, (), "x", 42, None, Custom()):
    assert probe(obj, "never_defined_here", marker) is marker
assert probe(Plain(), "value", marker) == 7
assert probe(Custom(), "attr", marker) is marker
assert probe(Custom(), "attr", None) is None
assert callable(probe([], "append", marker))
assert callable(probe(str, "strip", marker))
assert probe(Plain, "__name__", marker) == "Plain"
try:
    probe(Custom(), "error", marker)
except ValueError as exc:
    assert str(exc) == "real error"
else:
    raise AssertionError("real user error lost")
try:
    getattr(Plain(), "never_defined_here")
except AttributeError as exc:
    assert "never_defined_here" in str(exc)
else:
    raise AssertionError("two-argument miss suppressed")
gc.collect()
print("GETATTR_OPTIONAL_OK")
"""

OPTIONAL_MISS_ALLOCS = """from pcc.extern import extern, c_int64
allocation_count = extern("pcc_gc_metric_allocation_count", (), c_int64)

class Plain:
    pass

def probe(obj, default):
    return getattr(obj, "not_a_present_attribute", default)

o = Plain()
fallback = object()
i = 0
while i < 100:
    assert probe(o, fallback) is fallback
    i += 1
before = allocation_count()
i = 0
while i < 20000:
    assert probe(o, fallback) is fallback
    i += 1
after = allocation_count()
print(i, after - before)
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
@pytest.mark.parametrize("program,expected", ((OPTIONAL_MISS_PROGRAM, "GETATTR_OPTIONAL_OK\n"), (OPTIONAL_MISS_ALLOCS, None)))
def test_default_getattr_plain_miss_native(tmp_path, pcc_runtime_archive, program, expected):
    import os
    import subprocess
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "optional.py"
    source.write_text(program)
    executable = tmp_path / "optional"
    compile_python(str(source), str(executable), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            timeout=120, env=dict(os.environ, PATH="/nonexistent"))
    assert result.returncode == 0, result.stderr
    if expected is not None:
        assert result.stdout == expected
    else:
        iterations, allocations = map(int, result.stdout.split())
        assert iterations == 20000
        # Exact native baseline: 60,002 allocations for 20,000 misses;
        # this lane removes 40,000 exception and message allocations,
        # leaving the one residual allocation per loop iteration.
        assert allocations <= 21000, result.stdout


def test_default_getattr_does_not_prime_or_copy_exception_class_on_success():
    body = _function(_emit("def probe(receiver, fallback):\n"
                           "    return getattr(receiver, 'value', fallback)\n"))
    lookup = body.index('@py_obj_getattr_with_default(')
    cache = body.index('@py_subs_exc_cache_slot(')
    assert lookup < cache
    assert '@py_exc_builtin_class(' not in body[:cache]
    assert 'getattr.attribute_error' not in body


@pytest.mark.parametrize("fallback,pending,expected,events", (
    (11, False, 11, [("retain", 11)]),
    (11, True, None, []),
    (None, False, None, [("raise", "receiver", "name")]),
    (None, True, None, [("raise", "receiver", "name")]),
))
def test_known_miss_owns_only_the_actual_default(fallback, pending, expected, events):
    """The runtime port's known-miss gate selects one owner or preserves error."""
    import ast
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_obj_ops_dispatch.py"
    function = next(n for n in ast.parse(path.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == "_getattr_missing")
    actual_events = []
    namespace = dict(
        ptr_is_null=lambda value: value is None,
        null=lambda: None,
        py_err_occurred=lambda: pending,
        py_incref=lambda value: actual_events.append(("retain", value)),
        _raise_attribute_error=lambda o, name: actual_events.append(("raise", o, name)),
        # The receiver's type has no special method of this name.
        _builtin_type_special=lambda o, name: None,
        pcc_class_attr_res_note_missing=lambda o, name: None,
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
    assert namespace["_getattr_missing"]("receiver", "name", fallback) == expected
    assert actual_events == events


def test_getattr_reads_private_names_unless_the_default_changes_them():
    stable = _function(_emit("def probe(obj, name):\n    return getattr(obj, name)\n"))
    assert '@py_builtin_attr_name_text(' in stable and '@py_obj_getattr(' in stable
    assert '@pcc_gc_root_copy' not in stable
    changed = _function(_emit("def probe(obj, name, new):\n"
                              "    target = obj\n"
                              "    key = name\n"
                              "    return getattr(target, key, ((target := new), (key := 'other')))\n"))
    before_default = changed[:changed.index('walrus.binding')]
    for slot in ('receiver', 'name'):
        assert '@pcc_gc_root_copy_local(ptr %getattr.' + slot in before_default
    assert changed.rindex('walrus.binding') < changed.index('@py_builtin_attr_name_text(')
