"""Copies of whole lists and tuples: one item and one owner for each place."""
from pathlib import Path

import pytest

from pcc.proof import extract_shared_run as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

COUNTED = 'store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + more)'
READ = 'value = load_ptr(items, index * C_POINTER_SIZE)\n        if ptr_is_null(value) == 0 and is_tagged_int(value) == 0:\n            if alone'
FIRST = '        place: int = index\n'
STORED = 'store_ptr(out, place * C_POINTER_SIZE, value)'
NEXT = '            place = place + count\n'
STEP = '            filled = filled + 1\n        index = index + 1\n'
TAKEN = 'value = load_ptr(items, index * step * C_POINTER_SIZE)'
GIVEN = 'store_ptr(out, index * out_step * C_POINTER_SIZE, value)'
OWNED = '''                while owned < times:
                    py_incref(value)
                    owned = owned + 1
'''


ROOM = '            if length + count <= load_i64(a, PYLISTOBJECT_CAPACITY_OFFSET):\n'
LONGER = '''                store_i64(a, PYLISTOBJECT_LENGTH_OFFSET, length + count)
                status = 0
'''
NUMBER = 'store_ptr(items, (length + index) * C_POINTER_SIZE, tag_int(start + index * step))'
BYTE = 'store_ptr(items, (length + index) * C_POINTER_SIZE, tag_int(load_i8(data, index) & 255))'


def altered(name, old, new):
    text = (extract.RUNTIME / name).read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    assert old != new
    return {name: text.replace(old, new)}


def test_the_projection_is_current():
    assert (PROOF / 'shared_run_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'shared_run.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (COUNTED, COUNTED.replace('count + more', 'count + 1')),
    (COUNTED, COUNTED.replace('count + more', 'count + more + 1')),
    (READ, READ.replace('index *', '(index + 1) *')),
    (FIRST, FIRST.replace('= index', '= 0')),
    (STORED, STORED.replace('place *', '(place + 1) *')),
    (STORED, STORED.replace('place *', '0 *')),
    (NEXT, NEXT.replace('+ count', '+ 1')),
    (NEXT, NEXT.replace('+ count', '+ times')),
    (STEP, STEP.replace('index + 1', 'index + 2')),
    (TAKEN, TAKEN.replace('index * step', 'index')),
    (GIVEN, GIVEN.replace('index * out_step', '(index + out_step)')),
])
def test_a_wrong_place_or_count_has_no_proof(old, new):
    generated = extract.translate(altered('py_obj.py', old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered shared run>', 'pcc.proof.shared_run_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.shared_run')
    assert Path(error.value.path).name == 'shared_run.py'


@pytest.mark.parametrize('place', ['index', '(length + index + 1)', 'length'])
@pytest.mark.parametrize('store', [NUMBER, BYTE])
def test_a_small_int_at_a_wrong_place_has_no_proof(store, place):
    generated = extract.translate(altered('py_list.py', store, store.replace('(length + index)', place)))
    session = Session()
    session._check_source('<altered shared run>', 'pcc.proof.shared_run_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.shared_run')
    assert Path(error.value.path).name == 'shared_run.py'


@pytest.mark.parametrize('new', [
    NUMBER.replace('tag_int(start + index * step)', 'start'),
    NUMBER.replace('+ index * step', '+ step'),
])
def test_another_word_than_a_small_int_needs_a_review(new):
    with pytest.raises(Unsupported):
        extract.translate(altered('py_list.py', NUMBER, new))


@pytest.mark.parametrize('name,old,new', [
    ('py_obj.py', OWNED, OWNED.replace('owned + 1', 'owned + 2')),
    ('py_obj.py', OWNED, OWNED.replace('while', 'if')),
    ('py_obj.py', STEP, STEP.replace('filled + 1', 'filled + 2')),
    ('py_obj.py', 'if alone == 0 or _count_more_alone(value, times) == 0:', 'if _count_more_alone(value, times) == 0:'),
    ('py_obj.py', 'if alone == 0 or _count_more_alone(value, 1) == 0:', 'if alone == 0 or _count_more_alone(value, 2) == 0:'),
    ('py_list.py', 'pcc_gc_share_steps(items, step_v, count, out_items, 1)', 'pcc_gc_share_steps(items, step_v, want, out_items, 1)'),
    ('py_list.py', ROOM + '                pcc_gc_share_run(', '            if count > 0:\n                pcc_gc_share_run('),
    ('py_list.py', ROOM + '                items = ', '            if count > 0:\n                items = '),
    ('py_list.py', LONGER + '        _list_unlock_pair(a, source_locked)', LONGER.replace('length + count', 'count') + '        _list_unlock_pair(a, source_locked)'),
    ('py_list.py', LONGER + '        _list_unlock(a)', LONGER.replace('length + count', 'count') + '        _list_unlock(a)'),
    ('py_tuple.py', '    out = _tuple_new_or_raise(left + right)\n', '    out = _tuple_new_or_raise(left)\n'),
    ('py_tuple.py', '    if count <= _TUPLE_MOST_ITEMS // length:\n', '    if count > 0:\n'),
])
def test_another_change_asks_for_a_review(name, old, new):
    with pytest.raises(Unsupported):
        extract.translate(altered(name, old, new))


def test_the_short_count_asks_what_the_ordinary_one_asks():
    text = (extract.RUNTIME / 'py_obj.py').read_text(encoding='utf-8')
    start = text.index('def _count_more_alone(')
    end = text.index('@c_abi_export', start)
    for old, new in (('tag >= PY_TYPE_NONE', 'tag >= 0'), ('PY_FLAG_IMMORTAL', 'PY_FLAG_GC_TRACKED'), ('count < 0', 'count <= 0')):
        part = text[start:end]
        assert part.count(old) == 1
        with pytest.raises(Unsupported, match='the same questions'):
            extract.project({'py_obj.py': text[:start] + part.replace(old, new) + text[end:]})
