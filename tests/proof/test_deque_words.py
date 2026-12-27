"""Deque operations: each item is in one word, and the bounds hold them all."""
from pathlib import Path

import pytest

from pcc.proof import extract_deque_words as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

SLIDE = '        memmove(ptr_add(target, start * 8), ptr_add(items, first * 8), size * 8)\n'
FRONT_START = '            start = _ITEMS + spare - spare // 4 + more\n'
PUSH_FRONT = '''        first = first - 1
        store_ptr(items, first * 8, value)
'''
PUSH_FULL = '''            leaving = load_ptr(items, (end - 1) * 8)
            store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end - 1)
'''
PUSH_BACK = '''        store_ptr(items, end * 8, value)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end + 1)
'''
POP_BACK = '''        value = load_ptr(items, (end - 1) * 8)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end - 1)
'''
POP_FRONT = '''        value = load_ptr(items, first * 8)
        store_ptr(items, first * 8, tag_int(0))
        store_ptr(items, 0, tag_int(first + 1))
'''
NEAR = '        memmove(ptr_add(items, (first + 1) * 8), ptr_add(items, first * 8), (place - first) * 8)\n'
FAR = '        memmove(ptr_add(items, place * 8), ptr_add(items, (place + 1) * 8), (end - place - 1) * 8)\n'
INSERT = '''        memmove(ptr_add(items, (place + 1) * 8), ptr_add(items, place * 8), (end - place) * 8)
        store_ptr(items, place * 8, value)
'''
TURN_FRONT = '''                memmove(ptr_add(items, (first - moved) * 8), ptr_add(items, (end - moved) * 8), moved * 8)
                store_ptr(items, 0, tag_int(first - moved))
                store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end - moved)
'''
TURN_BACK = '''                memmove(ptr_add(items, end * 8), ptr_add(items, first * 8), moved * 8)
                _clear_room(items, first, first + moved)
                store_ptr(items, 0, tag_int(first + moved))
'''
COPY = '                value = load_ptr(items, (first + index) * 8)\n'
SEARCH = '        item = load_ptr(items, (first + index) * 8)\n'
LEFT = '            store_ptr(items, (first - 1 - index) * 8, load_ptr(words, index * 8))\n'
RIGHT = '''        memmove(ptr_add(items, end * 8), words, size * 8)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end + size)
'''
REPLACED = '    store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, _ITEMS + size)\n'


def altered(old, new):
    text = extract.SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    assert old != new
    return text.replace(old, new)


def test_the_projection_is_current():
    assert (PROOF / 'deque_words_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'deque_words.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (SLIDE, SLIDE.replace('size * 8)', '(size + 1) * 8)')),
    (SLIDE, SLIDE.replace('first * 8', '(first + 1) * 8')),
    (FRONT_START, FRONT_START.replace(' + more', '')),
    (FRONT_START, FRONT_START.replace('spare - spare // 4', 'spare + spare // 4')),
    (PUSH_FRONT, PUSH_FRONT.replace('first * 8', '(first + 1) * 8')),
    (PUSH_FULL, PUSH_FULL.replace('(end - 1) * 8', 'end * 8')),
    (PUSH_FULL, PUSH_FULL.replace('OFFSET, end - 1', 'OFFSET, end')),
    (PUSH_BACK, PUSH_BACK.replace('end * 8', '(end + 1) * 8')),
    (PUSH_BACK, PUSH_BACK.replace('end + 1', 'end + 2')),
    (POP_FRONT, POP_FRONT.replace('first + 1', 'first + 2')),
    (POP_BACK, POP_BACK.replace('OFFSET, end - 1', 'OFFSET, end - 2')),
    (NEAR, NEAR.replace('(first + 1) * 8', 'first * 8')),
    (NEAR, NEAR.replace('(place - first) * 8', '(place + 1 - first) * 8')),
    (FAR, FAR.replace('(end - place - 1)', '(end - place)')),
    (FAR, FAR.replace('(place + 1) * 8', 'place * 8')),
    (INSERT, INSERT.replace('(place + 1) * 8', '(place + 2) * 8')),
    (INSERT, INSERT.replace('(items, place * 8, value', '(items, (place + 1) * 8, value')),
    (TURN_FRONT, TURN_FRONT.replace('OFFSET, end - moved', 'OFFSET, end')),
    (TURN_FRONT, TURN_FRONT.replace('items, (first - moved) * 8', 'items, (first - 1) * 8')),
    (TURN_BACK, TURN_BACK.replace('tag_int(first + moved)', 'tag_int(first)')),
    (TURN_BACK, TURN_BACK.replace('ptr_add(items, end * 8)', 'ptr_add(items, (end - 1) * 8)')),
    (COPY, COPY.replace('first + index', 'first')),
    (SEARCH, SEARCH.replace('first + index', 'index')),
    ('        index = index + 1\n    pcc_list_unlock(core)\n    return answer\n',
     '        index = index + 2\n    pcc_list_unlock(core)\n    return answer\n'),
    (LEFT, LEFT.replace('first - 1 - index', 'first - index')),
    (LEFT, LEFT.replace('(first - 1 - index)', '(first - 1)')),
    (RIGHT, RIGHT.replace('end * 8', '(end + 1) * 8')),
    (RIGHT, RIGHT.replace('end + size', 'end + size + 1')),
    (REPLACED, REPLACED.replace('_ITEMS + size', 'size')),
])
def test_a_wrong_word_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered deque words>', 'pcc.proof.deque_words_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.deque_words')
    assert Path(error.value.path).name == 'deque_words.py'


@pytest.mark.parametrize('old,new', [
    # Owners, clearing and the order of the steps.
    (POP_FRONT, POP_FRONT.replace('        store_ptr(items, first * 8, tag_int(0))\n', '')),
    (TURN_BACK, TURN_BACK.replace('                _clear_room(items, first, first + moved)\n', '')),
    (PUSH_BACK, PUSH_BACK.replace('value', 'null()')),
    (POP_BACK, '        pcc_list_unlock(core)\n' + POP_BACK),
    ('                py_incref(value)\n                store_ptr(words, index * 8, value)\n',
     '                store_ptr(words, index * 8, value)\n'),
    ('    pcc_list_unlock(core)\n    py_decref(leaving)\n    if place < 0:\n',
     '    py_decref(leaving)\n    pcc_list_unlock(core)\n    if place < 0:\n'),
    ('    store_i64(taken, PYLISTOBJECT_LENGTH_OFFSET, 0)\n', ''),
    ('    _release_words(items, first, end)\n', ''),
    # Branches.
    ('if start < 0 or stop > size or changes !=', 'if start < 0 or stop > size + 1 or changes !='),
    ('_raise(_INDEX_ERROR, cstr("deque mutated during iteration"))', 'return'),
    ('same = py_str_eq(item, needle)', 'same = py_obj_eq(item, needle)'),
    ('    if place - first < end - place:\n', '    if place - first <= end - place:\n'),
    ('        if spare < size // 2:\n', '        if spare < 0:\n'),
    ('        if room >= more:\n', '        if room > more:\n'),
    ('    if first >= end:\n', '    if first > end:\n'),
    ('    if changes >= 0 and changes != seen:\n', '    if changes > 0 and changes != seen:\n'),
])
def test_other_changes_are_refused(old, new):
    with pytest.raises(Unsupported, match='unsupported keyword word source'):
        extract.translate(altered(old, new))
