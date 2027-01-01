"""A vector call's keyword values: what the mask owns is released once."""
from pathlib import Path

import pytest

from pcc.proof import extract_keyword_words as extract
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

OWNED = 'owned = owned | logical_shift_left_i64(1, index)'
FINISH = '''    index: int = 0
    while index < _VECTOR_FRAME_MAX_ARGS:
        if (owned & logical_shift_left_i64(1, index)) != 0:
            pcc_gc_store_root(ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE), null())
        index = index + 1
'''
REFUSE = '''    index = given
    while index < arity:
        word = ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE)
        if (owned & logical_shift_left_i64(1, index)) != 0:
            pcc_gc_store_root(word, null())
        index = index + 1
'''
PLAIN = '''    index: int = arity
    while index > given:
        index = index - 1
        kind = _tuple_borrow_known(kinds, index)
        default = _tuple_borrow_known(defaults, index)
        store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE, default)
'''
MAKE = '''    index: int = given
    while index < arity:
        if (factories & logical_shift_left_i64(1, index)) != 0:
            word = ptr_add(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE)
            store_ptr(word, 0, _factory_product(load_ptr(word, 0)))
            if ptr_is_null(load_ptr(word, 0)) != 0:
                break
            owned = owned | logical_shift_left_i64(1, index)
        index = index + 1
    return owned
'''
FILLED = '''            if owns != 0:
                ''' + OWNED + '''
'''


def altered(old, new):
    text = extract.SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


def test_the_projection_is_current():
    assert (PROOF / 'keyword_words_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'keyword_words.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (FILLED, FILLED.replace('(1, index)', '(1, index + 1)')),
    (MAKE, MAKE.replace('int = given', 'int = given + 1')),
    (MAKE, MAKE.replace('(factories & logical_shift_left_i64(1, index))', '(factories & logical_shift_left_i64(1, index + 1))')),
    (MAKE, MAKE.replace('index = index + 1', 'index = index + 2')),
    (MAKE, MAKE.replace('_SLOT + index)', '_SLOT + (index + 1))').replace(OWNED, OWNED.replace('index)', 'index + 1)'))),
    (FINISH, FINISH.replace('index: int = 0', 'index: int = 1')),
    (FINISH, FINISH.replace('_SLOT + index)', '_SLOT + (index + 1))')),
    (FINISH, FINISH.replace('(1, index)', '(1, index + 1)')),
    (FINISH, FINISH.replace('index = index + 1', 'index = index + 2')),
    ('_VECTOR_FRAME_MAX_ARGS = 8', '_VECTOR_FRAME_MAX_ARGS = 7'),
    (REFUSE, REFUSE.replace('index = given', 'index = given + 1')),
    (REFUSE, REFUSE.replace('_SLOT + index)', '_SLOT + (index + 1))')),
    (REFUSE, REFUSE.replace('(1, index)', '(1, 0)')),
    (REFUSE, REFUSE.replace('index = index + 1', 'index = index + 2')),
    (PLAIN, PLAIN.replace('_SLOT + index)', '_SLOT + (index + 1))')),
    (PLAIN, PLAIN.replace('_SLOT + index)', '_SLOT + given)')),
])
def test_a_wrong_release_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered vector call>', 'pcc.proof.keyword_words_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.keyword_words')
    assert Path(error.value.path).name == 'keyword_words.py'


@pytest.mark.parametrize('old,new', [
    (REFUSE, ''),
    (PLAIN, PLAIN.replace('index) * C_POINTER_SIZE, default)', 'index) * C_POINTER_SIZE, kind)')),
    (PLAIN, PLAIN.replace('int = arity', 'int = arity - 1')),
    (PLAIN, PLAIN.replace('index > given', 'index > given + 1')),
    (PLAIN, PLAIN.replace('index = index - 1', 'index = index - 2')),
    (PLAIN, PLAIN.replace('(defaults, index)', '(defaults, given)')),
    (' or ptr_is_null(default) != 0\n                or ptr_eq(_tuple_borrow_known(has_defaults, index), marked) == 0):', ' or ptr_is_null(default) != 0):'),
    (' or ptr_is_null(default) != 0\n', '\n'),
    # The caller would find what a declined call had written.
    ("""            while index < arity:
                store_ptr(frame, (_VECTOR_FRAME_ARGS_SLOT + index) * C_POINTER_SIZE, null())
                index = index + 1
            return 0
""", '            return 0\n'),
    ('if given < arity and named == 0 and count == 0 and only_rest == 0:', 'if given < arity and count == 0 and only_rest == 0:'),
    ('if filled == 0 and (given < arity or named != 0 or count > 0):', 'if given < arity or named != 0 or count > 0:'),
    (FILLED, FILLED.replace('owned | ', '')),
    (FILLED, FILLED.replace(OWNED, 'pass')),
    (FILLED, '            ' + OWNED + '\n'),
    (MAKE, MAKE.replace('owned | ', '')),
    (MAKE, MAKE.replace('!= 0:\n            word', '== 0:\n            word')),
    (MAKE, MAKE.replace('                break\n', '                pass\n')),
    (MAKE, MAKE.replace('(1, index)\n', '(1, given)\n')),
    ('        if py_err_occurred() == 0:\n            return owned\n', '        return owned\n'),
    ('            if default_kind != 0:\n                store_ptr', '            if default_kind == 1:\n                store_ptr'),
    ('if default_kind == 2:\n                factories', 'if default_kind != 0:\n                factories'),
    ('        return py_list_new(0)\n    if (ptr_eq(factory', '        return py_dict_new()\n    if (ptr_eq(factory'),
    ('_vector_rest_tuple(rest))\n            owns = 1', '_vector_rest_tuple(rest))'),
    ('kwargs, words, count))\n            owns = 1', 'kwargs, words, count))'),
    ('_tuple_borrow_known(names, index)))\n                owns = 1', '_tuple_borrow_known(names, index)))'),
    ('        value = load_ptr(load_ptr(sources, (start + index) * C_POINTER_SIZE), 0)\n'
     '        py_tuple_set_item(made, index, value)',
     '        value = load_ptr(load_ptr(sources, (start + index) * C_POINTER_SIZE), 0)\n'
     '        py_tuple_set_item(made, index, value)\n        py_decref(value)'),
    ('        # The caller holds every key and value, so this frees no other object.\n        py_decref(made)\n', ''),
    (FINISH, FINISH.replace('!= 0', '== 0')),
    ('''    if owned != 0:
        _vector_finish_owned(frame, owned, entry_name, result)
''', ''),
    ('n < 0 or arity > _VECTOR_FRAME_MAX_ARGS', 'n < 0'),
    ('''    if given > positional:
        if (stars & 1) == 0:
            return null()
        given = positional
''', ''),
    ('if first + index < given:', 'if first + index < arity:'),
    ('_VECTOR_FRAME_ARGS_SLOT = 1', '_VECTOR_FRAME_ARGS_SLOT = 0'),
])
def test_other_changes_are_refused(old, new):
    with pytest.raises(extract.Unsupported, match='unsupported keyword word source'):
        extract.translate(altered(old, new))
