"""A direct call's argument owners unwind once, on the call's error edge.

Publication of the result into the consumer's output slot is a store and
cannot raise, so it has no cleanup edge of its own.
"""
import re

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from tests.python.test_shared_call_binding import _emit, _function


# A parameter read is covered by its root; only owned temporaries and a read
# exposed to a later argument that may reach a gate (``[2]``) are pinned.
@pytest.mark.parametrize('arguments,owned_count,pinned_count', (
    ('value, value', 0, 0), ('[1], value', 1, 1),
    ('value, [2]', 1, 2), ('[1], [2]', 2, 2),
))
@pytest.mark.parametrize('handled', (False, True))
def test_publication_edges_release_arguments_once(arguments, owned_count, pinned_count,
                                                  handled, monkeypatch):
    call_user = L1CodeGen._call_user
    publish = L1CodeGen._publish_slot_call_owned
    active = []
    publications = []

    def observe_call(host, function, *args, **kwargs):
        selected = function.name == 'user_binding_callee'
        if selected:
            active.append(tuple(kwargs.get('pinned_arg_temps', ())))
        try:
            return call_user(host, function, *args, **kwargs)
        finally:
            if selected:
                active.pop()

    def observe_publication(host, slot, value, **kwargs):
        if active and kwargs.get('label') == 'user call':
            publications.append((active[-1], str(value)))
        return publish(host, slot, value, **kwargs)

    monkeypatch.setattr(L1CodeGen, '_call_user', observe_call)
    monkeypatch.setattr(L1CodeGen, '_publish_slot_call_owned', observe_publication)
    source = ('def callee(left, right):\n    return right\n'
              'def take(*, value, **extras):\n    return value\n'
              'def probe(value):\n')
    statement = 'return take(value=callee(' + arguments + '))\n'
    if handled:
        source += '    try:\n        ' + statement + '    except RuntimeError:\n        return None\n'
    else:
        source += '    ' + statement
    body = _function(_emit(source))
    assert len(publications) == 1
    arguments, returned = publications[0]
    assert len(arguments) == pinned_count
    assert sum(owned for value, owned in arguments) == owned_count
    # One collector: nothing is pinned and publication has no cleanup edge.
    assert '@pcc_gc_unpin(' not in body
    assert 'publication.arguments.cleanup' not in body
    call = re.search(r'^\s*' + re.escape(returned) + r' = call [^\n]*@user_binding_callee\([^\n]*\)\n', body, re.M)
    assert call is not None
    after = body[call.end():]
    assert after.lstrip().startswith('store ptr ' + returned + ', ptr ')
    # The call's error check is the next conditional branch in its block.
    branch = re.search(r'^\s*br i1 [^\n]*', after, re.M)
    assert branch is not None and not re.search(r'^\S', after[:branch.start()], re.M)
    error_target = re.search(r'label %"?([-.\w]+)', branch[0]).group(1)
    owned = [str(value) for value, is_owned in arguments if is_owned]
    if owned:
        assert error_target.startswith('call.err.cleanup'), branch[0]
        cleanup = re.search(r'^' + re.escape(error_target) + r':\n(.*?)(?=^\S|\Z)', body, re.M | re.S)
        assert cleanup is not None
        assert len(re.findall(r'\bcall [^\n]*@pcc_gc_release\(', cleanup[1])) == owned_count
        for value in owned:
            assert cleanup[1].count('@pcc_gc_release(ptr ' + value + ')') == 1, value
    else:
        # No argument owner to unwind: no argument cleanup edge.
        assert not error_target.startswith('call.err.cleanup'), branch[0]
