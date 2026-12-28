"""Zip call publication, rooted loop operands, and exception-edge balance.

``zip(first, second)`` makes the runtime's lazy iterator directly, and any other
call goes through its class. The iterator reaches a consumer's operand root on
the instruction after the call.
Host lowering and CFG checks do not qualify the runtime iterator itself or
replace native execution under all five collectors.
"""
import re

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from tests.python.test_shared_call_binding import _emit, _function

_ZIP_KIND = 2

# The eager producer zip used to lower to; none of it may remain.
_EAGER_MARKERS = ('@py_zip_star(', 'zip.strict.bad', 'zip.scalar.bad',
                  'zip.elem.bad', 'zip.result.operand')


def _zip_calls(text):
    """Each zip call: the class value or None for a direct call, the result,
    and the line after the call."""
    classes = set(re.findall(r'^  (%zip\.type[^ ]*) = call ptr \(i64\) @py_iter_adapter_type\(i64 '
                             + str(_ZIP_KIND) + r'\)$', text, re.M))
    calls = [(None, match.group(1), text[match.end():].splitlines()[0]) for match in
             re.finditer(r'^  (%[^ ]+) = call ptr \(ptr, ptr\) @py_zip_of_two\([^\n]*\)\n', text, re.M)]
    for match in re.finditer(r'^  (%[^ ]+) = call ptr \(ptr, ptr, ptr\) @py_obj_call\((ptr (%[^ ,]+)), [^\n]*\)\n',
                             text, re.M):
        if match.group(3) in classes:
            following = text[match.end():].splitlines()[0]
            calls.append((match.group(3), match.group(1), following))
    return calls


def _assert_no_eager_producer(text):
    for marker in _EAGER_MARKERS:
        assert marker not in text, marker
    # One collector: no address lease is taken (item 2 (d)).
    assert not re.search(r'\bcall\b[^\n]*@pcc_gc_foreign_lease_acquire\(', text)
    assert not re.search(r'\bcall\b[^\n]*@pcc_gc_foreign_lease_release\(', text)


EXPRESSIONS = (
    'zip(first, second)', 'zip(first, second, strict=True)',
    'zip(first, second, strict=False)', 'zip(mapping, second)',
    'zip(*rows)', 'dict(zip(first, second))',
)


@pytest.mark.parametrize('expression', EXPRESSIONS)
@pytest.mark.parametrize('site', ('argument', 'default', 'return', 'discard', 'later-error'))
def test_zip_publication_contexts(expression, site):
    prefix = ('def take(*, value, later=None, **extras):\n    return value\n'
              'def fail():\n    raise ValueError("later")\n')
    if site == 'default':
        body = '    def saved(item=' + expression + '):\n        return item\n    return saved()\n'
    elif site == 'return':
        body = '    return ' + expression + '\n'
    elif site == 'discard':
        body = '    ' + expression + '\n    return None\n'
    else:
        body = '    return take(value=' + expression + (', later=fail()' if site == 'later-error' else '') + ')\n'
    text = _emit(prefix + 'def probe(first: list, second: list, mapping: dict, rows: list):\n' + body)
    function = _function(text)
    _assert_no_eager_producer(function)
    calls = _zip_calls(function)
    assert len(calls) == 1, calls
    cls, result, following = calls[0]
    assert (cls is None) == ('strict=' not in expression and '*rows' not in expression)
    if 'strict=' in expression:
        # The keyword reaches the class: no positional-only call.
        assert not re.search(r'@py_obj_call\(ptr %zip\.type[^,]*, ptr [^,]+, ptr %none', function)
    # The consumer's operand root (dict()'s source operand for dict(zip(...))),
    # or the call's own root where the consumer has none (a return, a
    # discarded value), holds the iterator before any cleanup.
    assert following.lstrip().startswith('store ptr ' + result + ','), following
    if expression.startswith('dict('):
        root = r'%dict\.constructor\.source\.operand'
    elif site in ('return', 'discard'):
        root = r'%zip\.value\.operand' if cls is not None else r'%py_zip_of_two\.result\.operand'
    else:
        root = None
    if root is not None:
        assert re.search(r'store ptr ' + re.escape(result) + r', ptr ' + root, following), following


@pytest.mark.parametrize('expression', EXPRESSIONS)
def test_zip_success_and_error_paths_have_balanced_root_stacks(expression):
    from tests.python.test_slot_call_lexical_roots import _emit as emit_roots
    from pcc.backend.self_backend_prepare import prepare_module_for_target
    from pcc.backend.self_backend_precise_stackmaps import build_stack_map_plans
    from pcc.backend.self_backend_x86_64_linux import _aggregate_returned_indirect
    source = ('def take(*, value, later, **extras):\n    return value\n'
              'def fail():\n    raise ValueError("later")\n'
              'def probe(first, second, mapping: dict, rows):\n    try:\n'
              '        return take(value=' + expression + ', later=fail())\n'
              '    except Exception:\n        return None\n')
    codegen, text = emit_roots(source)
    prepared = prepare_module_for_target(text, aggregate_returned_indirect=_aggregate_returned_indirect)
    plans = build_stack_map_plans(prepared.functions, prepared.globals_, target='x86_64-linux')
    assert len(plans) == len(prepared.functions)
    assert all(flag is None and lifo for _slot, flag, lifo in codegen._slot_call_root_records)


def test_zip_call_result_is_published_once_into_the_consumer_sink(monkeypatch):
    original = L1CodeGen._publish_slot_call_owned
    labels = []

    def publish(self, slot, value, *, label="owned result"):
        labels.append(label)
        return original(self, slot, value, label=label)

    monkeypatch.setattr(L1CodeGen, '_publish_slot_call_owned', publish)
    _emit('def take(*, value, **extras):\n    return value\n'
          'def probe(first: dict, second):\n    return take(value=zip(first, second))\n')
    assert labels.count('py_zip_of_two') == 1 and 'zip call' not in labels
    labels.clear()
    _emit('def take(*, value, **extras):\n    return value\n'
          'def probe(rows):\n    return take(value=zip(*rows))\n')
    assert labels.count('zip call') == 1


def test_zip_generator_source_remains_a_caller_owned_result():
    text = _emit('def probe(fields: list, values: tuple):\n'
                 '    return dict(zip((name for name, unused in fields), values))\n')
    function = _function(text)
    _assert_no_eager_producer(function)
    calls = _zip_calls(function)
    assert len(calls) == 1, calls
    _cls, result, following = calls[0]
    assert following.lstrip().startswith('store ptr ' + result + ','), following
