"""Whole-dict copies and merges: each owner that they make or displace ends in one place."""
from pathlib import Path

import pytest

from pcc.proof import extract_dict_words as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

KEEP = '''            word = ptr_add(out, count * DICTENTRY_SIZE)
            store_i64(word, DICTENTRY_HASH_OFFSET, load_i64(entry, DICTENTRY_HASH_OFFSET))
            store_ptr(word, DICTENTRY_KEY_OFFSET, key)
            store_ptr(word, DICTENTRY_VALUE_OFFSET, value)
            count = count + 1
'''
KEYS = '''                store_i64(words, count * 16, load_i64(entry, DICTENTRY_HASH_OFFSET))
                store_ptr(words, count * 16 + 8, key)
                count = count + 1
'''
VALUES = '''        entry = ptr_add(entries, index * DICTENTRY_SIZE)
        py_incref(value)
        store_i64(entry, DICTENTRY_HASH_OFFSET, load_i64(keys, index * 16))
        store_ptr(entry, DICTENTRY_KEY_OFFSET, load_ptr(keys, index * 16 + 8))
        store_ptr(entry, DICTENTRY_VALUE_OFFSET, value)
        index = index + 1
'''
READ = '''            word = ptr_add(words, index * DICTENTRY_SIZE)
            key = load_ptr(word, DICTENTRY_KEY_OFFSET)
            hash_value: int = load_i64(word, DICTENTRY_HASH_OFFSET)
'''
WALK = '''            entry = ptr_add(entries, position * DICTENTRY_SIZE)
            position = position + 1
'''
SWAP = '''                store_ptr(field, 0, load_ptr(word, DICTENTRY_VALUE_OFFSET))
                store_ptr(word, DICTENTRY_VALUE_OFFSET, old)
                index = index + 1
'''
MOVE = '''                store_ptr(word, DICTENTRY_KEY_OFFSET, null())
                store_ptr(word, DICTENTRY_VALUE_OFFSET, null())
                store_i64(indices, load_i64(insert_slot, 0) * 8, used)
'''
MOVED = '''                store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, load_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET) + 1)
                index = index + 1
'''
DROP = '''        word = ptr_add(words, index * DICTENTRY_SIZE)
        key = load_ptr(word, DICTENTRY_KEY_OFFSET)
        value = load_ptr(word, DICTENTRY_VALUE_OFFSET)
        store_ptr(word, DICTENTRY_KEY_OFFSET, null())
        store_ptr(word, DICTENTRY_VALUE_OFFSET, null())
        py_decref(value)
        py_decref(key)
        index = index + 1
'''


def altered(old, new):
    text = extract.SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    assert old != new
    return text.replace(old, new)


def test_the_projection_is_current():
    assert (PROOF / 'dict_words_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'dict_words.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (KEEP, KEEP.replace('count * DICT', '(count + 1) * DICT')),
    (KEEP, KEEP.replace('count = count + 1', 'count = count + 2')),
    (KEEP, KEEP.replace('count = count + 1', 'count = count')),
    (KEYS, KEYS.replace("count * 16", "0 * 16")),
    (KEYS, KEYS.replace('count = count + 1', 'count = count + 2')),
    (VALUES, VALUES.replace('(keys, index *', '(keys, (index + 1) *')),
    (VALUES, VALUES.replace('(entries, index *', '(entries, 0 *')),
    (VALUES, VALUES.replace('index = index + 1', 'index = index + 2')),
    (READ, READ.replace('index * DICT', '(index + 1) * DICT')),
    (WALK, WALK.replace('position * DICT', '(position + 1) * DICT')),
    (WALK, WALK.replace('position = position + 1', 'position = position + 2')),
    (SWAP, SWAP.replace('index = index + 1', 'index = index + 2')),
    (MOVED, MOVED.replace('index = index + 1', 'index = index + 2')),
    (DROP, DROP.replace('index * DICT', '0 * DICT')),
    (DROP, DROP.replace('index = index + 1', 'index = index + 2')),
])
def test_a_wrong_word_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered dict words>', 'pcc.proof.dict_words_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.dict_words')
    assert Path(error.value.path).name == 'dict_words.py'


@pytest.mark.parametrize('old,new', [
    ('            py_incref(key)\n            py_incref(value)\n', '            py_incref(key)\n'),
    (KEYS, KEYS.replace('count * 16, load', '(count + 1) * 16, load')),
    (VALUES, VALUES.replace('        py_incref(value)\n', '')),
    (SWAP, SWAP.replace('                store_ptr(word, DICTENTRY_VALUE_OFFSET, old)\n', '')),
    (SWAP, SWAP.replace('                index = ', '                py_decref(old)\n                index = ')),
    ('if _dict_release_is_quiet(old) == 0 and', 'if _dict_release_is_quiet(old) != 0 and'),
    ('        if size != expected:\n', '        if size < expected:\n'),
    ('                skip = skip - 1\n', '                skip = skip - 2\n'),
    ('1, 0, done, count)', '1, 0, 0, count)'),
    ('                if merging != 0:\n                    return index', '                if merging != 0:\n                    return count'),
    (MOVE, MOVE.replace('                store_ptr(word, DICTENTRY_VALUE_OFFSET, null())\n', '')),
    (DROP, DROP.replace('        store_ptr(word, DICTENTRY_KEY_OFFSET, null())\n', '')),
    (DROP, DROP.replace('        py_decref(value)\n', '')),
    ('        _dict_drop_run(words, index, reached)\n', '        _dict_drop_run(words, index, last)\n'),
    ('            and (old_capacity == _DICT_NO_TABLES or load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET) == 0)):\n', '            ):\n'),
    ('    if taken != 0 and old_capacity != _DICT_NO_TABLES:\n', '    if taken != 0:\n'),
    ('    if _dict_take_tables(d, kept) != 0:\n        return 1\n', '    _dict_take_tables(d, kept)\n'),
])
def test_other_changes_are_refused(old, new):
    with pytest.raises(Unsupported, match='unsupported keyword word source'):
        extract.translate(altered(old, new))
