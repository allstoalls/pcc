"""A builtin iterator hands its references over, each to one place."""
from pathlib import Path

import pytest

from pcc.proof import extract_moved_owners as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

FIRST = '    store_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET, first)\n'
SECOND = '    store_ptr(pair, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE, second)\n'
LOST = '    if ptr_is_null(pair) != 0:\n        py_decref(first)\n        py_decref(second)\n'
TAKE = 'length * C_POINTER_SIZE, load_ptr(item_slot, 0))\n'
GROWN = '        store_ptr(item_slot, 0, null())\n        store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)\n'
GIVEN = '        py_list_append(lst, item)\n        py_decref(item)\n'
COUNT = '    _state_give(made, _STATE_AT, count)\n'
FLAG = '    _state_give(made, _STATE_STRICT, flag)\n'
KEPT = '    _state_give(made, _STATE_SOURCE, it)\n    _state_give(made, _STATE_FN, fn)\n'
LAST = '    _state_give(made, _STATE_AT, at)\n'
INDEX = '    at = _reverse_index(count - 1)\n    if ptr_is_null(at) != 0:\n        py_decref(made)\n'


def altered(file, old, new):
    text = (extract.RUNTIME / file).read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    assert old != new
    return {file: text.replace(old, new)}


def test_the_projection_is_current():
    assert (PROOF / 'moved_owners_source.py').read_text() == extract.translate()


def test_explicit_pointer_multiples_keep_the_same_pair_places():
    first = FIRST.replace('OFFSET,', 'OFFSET + 0 * C_POINTER_SIZE,')
    second = SECOND.replace('C_POINTER_SIZE', '1 * C_POINTER_SIZE')
    assert extract.translate(altered('py_tuple.py', FIRST + SECOND, first + second)) == extract.translate()


@pytest.mark.parametrize('displacement', [
    '1 * 0 * C_POINTER_SIZE',  # Overwrites the first owner.
    '1 + 2 * C_POINTER_SIZE',  # Unaligned and outside the pair.
    'True * C_POINTER_SIZE',
    '-1 * C_POINTER_SIZE',
])
def test_unmodeled_pair_displacement_requires_review(displacement):
    second = SECOND.replace('C_POINTER_SIZE', '(' + displacement + ')')
    with pytest.raises(Unsupported, match='place '):
        extract.translate(altered('py_tuple.py', SECOND, second))


def test_the_theorems_check():
    proof = str(PROOF / 'moved_owners.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('file,old,new', [
    ('py_tuple.py', FIRST, FIRST.replace('OFFSET,', 'OFFSET + C_POINTER_SIZE,')),
    ('py_tuple.py', SECOND, SECOND.replace(' + C_POINTER_SIZE', ' + 2 * C_POINTER_SIZE')),
    ('py_tuple.py', LOST, LOST.replace('(second)', '(first)')),
    ('py_list.py', TAKE, TAKE.replace('length *', '(length + 1) *')),
    ('py_list.py', GROWN, GROWN.replace('length + 1', 'length + 2')),
    ('py_list.py', GROWN, GROWN.replace('length + 1', 'length')),
    ('py_list.py', GIVEN, GIVEN.replace('        py_decref(item)\n', '')),
    ('py_list.py', GIVEN, GIVEN + '        py_decref(item)\n'),
    ('py_list.py', GIVEN, GIVEN + '    py_decref(item)\n'),
    ('py_iter.py', COUNT, COUNT.replace('_STATE_AT', '_STATE_SOURCE')),
    ('py_iter.py', FLAG, FLAG.replace('_STATE_STRICT', '_STATE_FN')),
    ('py_iter.py', KEPT, KEPT.replace('_STATE_FN', '_STATE_SOURCE')),
    ('py_iter.py', LAST, LAST.replace('_STATE_AT', '_STATE_DICT')),
    ('py_iter.py', '_STATE_FIELDS = 4\n', '_STATE_FIELDS = 2\n'),
])
def test_a_wrong_place_has_no_proof(file, old, new):
    generated = extract.translate(altered(file, old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered moved owners>', 'pcc.proof.moved_owners_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.moved_owners')
    assert Path(error.value.path).name == 'moved_owners.py'


@pytest.mark.parametrize('file,old,new', [
    ('py_list.py', 'if length < load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET) and (load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) == 0:',
     'if length <= load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET) and (load_i32(lst, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING) == 0:'),
    ('py_list.py', GROWN, GROWN.replace('        store_ptr(item_slot, 0, null())\n', '')),
    ('py_list.py', GIVEN, '        py_decref(item)\n        py_list_append(lst, item)\n'),
    ('py_list.py', '    if _list_take(lst, given) == 0:\n', '    if _list_take(lst, given) != 0:\n'),
    ('py_iter.py', '    py_incref(fn)\n' + KEPT, KEPT),
    ('py_iter.py', '    py_incref(flag)\n', ''),
    ('py_iter.py', INDEX, INDEX.replace('        py_decref(made)\n', '')),
    ('py_iter.py', '    number = py_int_from_i64(index)\n', '    number = tag_int(index)\n'),
    ('py_tuple.py', SECOND + '    _tuple_track_if_needed(pair, 2)\n', SECOND),
])
def test_another_change_asks_for_a_review(file, old, new):
    text = (extract.RUNTIME / file).read_text(encoding='utf-8')
    if text.count(old) != 1:
        pytest.fail(f'{text.count(old)} of {old!r}')
    with pytest.raises(Unsupported):
        extract.translate({file: text.replace(old, new)})
