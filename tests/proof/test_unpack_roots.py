"""Unpacking into local roots: each item gets one owner, each old one is released once."""
import ast
from pathlib import Path

import pytest

from pcc.proof import extract_unpack_roots as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, functions_of, statements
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
STORE = '''    index: int = 0
    while index < count:
        root = load_ptr(roots, index * C_POINTER_SIZE)
        if (owned & logical_shift_left_i64(1, index)) != 0:
            pcc_gc_store_root_take(root, load_ptr(taken, index * C_POINTER_SIZE))
        else:
            store_ptr(root, 0, load_ptr(taken, index * C_POINTER_SIZE))
        index = index + 1
'''
ZIP = '''    index: int = 0
    while index < count:
        item = _adapter_step(pcc_gc_load_ptr(its, ptr_add(its, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)))
'''
DROP = '''            while index > 0:
                index = index - 1
                py_decref(load_ptr(taken, index * C_POINTER_SIZE))
'''
KEEP = '''        store_ptr(taken, index * C_POINTER_SIZE, item)
        index = index + 1
    py_unpack_store_roots(taken, roots, count, owned)
'''
GIVE = '''    index: int = 0
    while index < count:
        item = py_obj_iter_next(it)
        if ptr_is_null(item) != 0:
            break
        store_ptr(load_ptr(roots, index * C_POINTER_SIZE), 0, item)
        index = index + 1
'''
SHORT = '''        _raise_unpacked_count(cstr("not enough values to unpack (expected "), count, index)
        return -1
'''
MORE = '''    py_decref(extra)
    # CPython says how many there are where the source knows it.
'''


def altered(old, new):
    """The source of the functions, with ``old`` replaced where it stands."""
    changed = {}
    for name in extract.FUNCTIONS:
        text = extract.source(name)
        if old in text:
            assert text.count(old) == 1, (old, text.count(old))
            changed[name] = text.replace(old, new)
    assert changed, old
    return changed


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
    (STORE, STORE.replace('int = 0', 'int = 1')),
    (STORE, STORE.replace('(roots, index', '(roots, (index + 1)')),
    (STORE, STORE.replace('(taken, index', '(taken, 0')),
    (STORE, STORE.replace('(1, index)', '(1, index + 1)')),
    (STORE, STORE.replace('index = index + 1', 'index = index + 2')),
    (ZIP, ZIP.replace('int = 0', 'int = 1')),
    (ZIP, ZIP.replace('OFFSET + index', 'OFFSET + (index + 1)')),
    (KEEP, KEEP.replace('(taken, index', '(taken, 0')),
    (KEEP, KEEP.replace('index + 1', 'index + 2')),
    (DROP, DROP.replace('(taken, index', '(taken, 0')),
    (DROP, DROP.replace('(taken, index', '(taken, (index + 1)')),
    (GIVE, GIVE.replace('int = 0', 'int = 1')),
    (GIVE, GIVE.replace('(roots, index', '(roots, 0')),
    (GIVE, GIVE.replace('index + 1', 'index + 2')),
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
    (STORE, STORE + '    py_decref(taken)\n'),
    (ZIP, ZIP.replace('_adapter_step', 'py_obj_iter_next')),
    (DROP, DROP.replace('index > 0', 'index > 1')),
    (DROP, DROP.replace('py_decref', 'py_incref')),
    (KEEP, KEEP.replace('    py_unpack', '    py_decref(its)\n    py_unpack')),
    (KEEP, KEEP.replace('count, owned', 'count, 0')),
    ('    if py_tuple_len(its) != count:\n        py_decref(its)\n        return 1\n', ''),
    ('count > _UNPACK_WORDS or ', ''),
    (LIST + '        pcc_list_unlock(source)\n', '        pcc_list_unlock(source)\n' + LIST),
    ('        if load_i64(source, PYTUPLEOBJECT_LEN_OFFSET) != count:\n            return 0\n        while',
     '        while'),
    ('is_tagged_int(source) != 0 or count > _UNPACK_ROOTS', 'is_tagged_int(source) != 0'),
    (GIVE, GIVE.replace('            break\n', '            return 0\n')),
    (SHORT, SHORT.replace('-1', '0')),
    (MORE, MORE.replace('    py_decref(extra)\n', '')),
    (MORE, MORE.replace('py_decref', 'py_incref')),
    ('    if index == count:\n        extra = ', '    if index != count:\n        extra = '),
])
def test_other_changes_are_refused(old, new):
    with pytest.raises(Unsupported, match='unsupported keyword word source'):
        extract.translate(altered(old, new))


def test_names_are_unpacked_by_the_proven_functions():
    """py_unpack_names adds to them that the words are empty roots, and that an error drops them from the last."""
    body = [ast.unparse(node) for node in statements(functions_of(RUNTIME, "py_iter.py")["py_unpack_names"])]
    assert body == [
        "if py_unpack_into_roots(source, roots, count, owned) != 0:\n    return 0",
        "taken = stack_alloc(_UNPACK_WORDS * C_POINTER_SIZE)",
        "memset(taken, 0, _UNPACK_WORDS * C_POINTER_SIZE)",
        "words = stack_alloc(_UNPACK_WORDS * C_POINTER_SIZE)",
        "index: int = 0",
        "while index < count:\n"
        "    store_ptr(words, index * C_POINTER_SIZE, ptr_add(taken, index * C_POINTER_SIZE))\n"
        "    index = index + 1",
        "if py_unpack_any_into_roots(source, words, count) != 0:\n"
        "    while index > 0:\n"
        "        index = index - 1\n"
        "        py_decref(load_ptr(taken, index * C_POINTER_SIZE))\n"
        "    return -1",
        "py_unpack_store_roots(taken, roots, count, owned)",
        "return 0",
    ]
