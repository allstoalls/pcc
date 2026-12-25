"""Set operations: each key kept in a word gets one owner, which ends in one place."""
from pathlib import Path

import pytest

from pcc.proof import extract_set_words as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

KEEP = '''                    py_incref(key)
                    store_i64(words, count * 16, hash_value)
                    store_ptr(words, count * 16 + 8, key)
                    count = count + 1
'''
ITEM = '''        key = load_ptr(items, count * 8)
'''
LISTED = '''        py_incref(key)
        store_i64(words, count * 16, _set_scalar_hash(key, kind))
        store_ptr(words, count * 16 + 8, key)
        count = count + 1
'''
READ = '''            key = load_ptr(words, index * 16 + 8)
            hash_value: int = load_i64(words, index * 16)
'''
MOVE = '''                    store_ptr(entries, place * 16 + 8, key)
                    store_ptr(words, index * 16 + 8, null())
                    size = size + 1
                index = index + 1
'''
DROP = '''    index: int = 0
    while index < count:
        py_decref(load_ptr(words, index * 16 + 8))
        index = index + 1
    free(words)
'''


def altered(old, new):
    text = extract.SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    assert old != new
    return text.replace(old, new)


def test_the_projection_is_current():
    assert (PROOF / 'set_words_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'set_words.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (KEEP, KEEP.replace('(words, count *', '(words, (count + 1) *')),
    (KEEP, KEEP.replace('count = count + 1', 'count = count + 2')),
    (KEEP, KEEP.replace('count = count + 1', 'count = count')),
    (ITEM, ITEM.replace('count * 8', '(count + 1) * 8')),
    (LISTED, LISTED.replace('(words, count *', '(words, 0 *')),
    (LISTED, LISTED.replace('count = count + 1', 'count = count + 2')),
    (READ, READ.replace('index * 16', '(index + 1) * 16')),
    (MOVE, MOVE.replace('(words, index *', '(words, (index + 1) *')),
    (MOVE, MOVE.replace('index = index + 1', 'index = index + 2')),
    (DROP, DROP.replace('int = 0', 'int = 1')),
    (DROP, DROP.replace('(words, index *', '(words, 0 *')),
    (DROP, DROP.replace('index = index + 1', 'index = index + 2')),
])
def test_a_wrong_word_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered set words>', 'pcc.proof.set_words_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.set_words')
    assert Path(error.value.path).name == 'set_words.py'


@pytest.mark.parametrize('old,new', [
    (KEEP, KEEP.replace('py_incref(key)', 'pcc_list_unlock(key)')),
    (KEEP, KEEP.replace('count * 16, hash', '(count + 1) * 16, hash')),
    (LISTED, LISTED.replace('        py_incref(key)\n', '')),
    (READ, READ.replace('index * 16)', '(index + 1) * 16)')),
    (MOVE, MOVE.replace('null()', 'key')),
    (MOVE, MOVE.replace('                    store_ptr(words, index * 16 + 8, null())\n', '')),
    (MOVE, MOVE.replace('                index = ', '                py_decref(key)\n                index = ')),
    (DROP, DROP.replace('py_decref', 'py_incref')),
    (DROP, DROP.replace('index < count', 'index < count - 1')),
    ('            if place != capacity:\n                if place < 0:\n                    place = -1 - place\n',
     '            if place != capacity:\n                if place >= 0:\n                    place = -1 - place\n'),
    ('    _set_put_words(target, words, load_i64(count, 0))\n    _set_drop_words(words, load_i64(count, 0))\n',
     '    _set_drop_words(words, load_i64(count, 0))\n    _set_put_words(target, words, load_i64(count, 0))\n'),
    ('    if status != 1:\n        _set_drop_words(words, load_i64(kept, 0))\n        return null()\n',
     '    if status != 1:\n        return null()\n'),
    ('                if count >= room:\n', '                if count > room:\n'),
])
def test_other_changes_are_refused(old, new):
    with pytest.raises(Unsupported, match='unsupported keyword word source'):
        extract.translate(altered(old, new))
