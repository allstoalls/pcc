"""Unpacking into local roots: each item gets one owner, each old one is released once."""
from pathlib import Path

import pytest

from pcc.proof import extract_unpack_roots as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

TUPLE = '''        while index < count:
            item = pcc_gc_load_ptr(source, ptr_add(source, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
            py_incref(item)
            store_ptr(taken, index * C_POINTER_SIZE, item)
            index = index + 1
'''
LIST = '''        while index < count:
            item = pcc_gc_load_ptr(source, ptr_add(items, index * C_POINTER_SIZE))
            py_incref(item)
            store_ptr(taken, index * C_POINTER_SIZE, item)
            index = index + 1
'''
STORE = '''    index = 0
    while index < count:
        root = load_ptr(roots, index * C_POINTER_SIZE)
        if (owned & logical_shift_left_i64(1, index)) != 0:
            pcc_gc_store_root_take(root, load_ptr(taken, index * C_POINTER_SIZE))
        else:
            store_ptr(root, 0, load_ptr(taken, index * C_POINTER_SIZE))
        index = index + 1
'''


def altered(old, new):
    text = extract.SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def test_the_projection_is_current():
    assert (PROOF / 'unpack_roots_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'unpack_roots.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (TUPLE, TUPLE.replace('OFFSET + index', 'OFFSET + (index + 1)')),
    (TUPLE, TUPLE.replace('(taken, index', '(taken, 0')),
    (TUPLE, TUPLE.replace('index = index + 1', 'index = index + 2')),
    (LIST, LIST.replace('(items, index', '(items, (index + 1)')),
    (LIST, LIST.replace('(taken, index', '(taken, (index + 1)')),
    (LIST, LIST.replace('index = index + 1', 'index = index + 2')),
    (STORE, STORE.replace('index = 0', 'index = 1')),
    (STORE, STORE.replace('(roots, index', '(roots, (index + 1)')),
    (STORE, STORE.replace('(taken, index', '(taken, 0')),
    (STORE, STORE.replace('(1, index)', '(1, index + 1)')),
    (STORE, STORE.replace('index = index + 1', 'index = index + 2')),
])
def test_a_wrong_position_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered unpacking>', 'pcc.proof.unpack_roots_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.unpack_roots')
    assert Path(error.value.path).name == 'unpack_roots.py'


@pytest.mark.parametrize('old,new', [
    (TUPLE, TUPLE.replace('            py_incref(item)\n', '')),
    (LIST, LIST.replace('py_incref(item)', 'py_decref(item)')),
    (STORE, STORE.replace('!= 0', '== 0')),
    (STORE, STORE.replace('pcc_gc_store_root_take', 'pcc_gc_store_root')),
    (STORE, STORE.replace('store_ptr(root', 'pcc_gc_store_root_take(root').replace('root, 0, ', 'root, ')),
    (STORE, STORE + '    py_decref(source)\n'),
    (LIST + '        pcc_list_unlock(source)\n', '        pcc_list_unlock(source)\n' + LIST),
    ('        if load_i64(source, PYTUPLEOBJECT_LEN_OFFSET) != count:\n            return 0\n        while',
     '        while'),
    ('is_tagged_int(source) != 0 or count > _UNPACK_ROOTS', 'is_tagged_int(source) != 0'),
])
def test_other_changes_are_refused(old, new):
    with pytest.raises(Unsupported, match='unsupported keyword word source'):
        extract.translate(altered(old, new))
