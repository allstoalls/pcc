"""A slice of a list changes: each owner goes out once or stays, once."""
from pathlib import Path

import pytest

from pcc.proof import extract_slice_owners as extract
from pcc.proof.extract_keyword_words import Unsupported
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

TAKE = 'memmove(gone, ptr_add(items, lo * C_POINTER_SIZE), count * C_POINTER_SIZE)'
TAIL = '''                ptr_add(items, (lo + fresh) * C_POINTER_SIZE), ptr_add(items, (lo + count) * C_POINTER_SIZE),
                (length - lo - count) * C_POINTER_SIZE)
        return length - count + fresh
'''
SPOT = '        place: int = lo + index * step\n'
BETWEEN = '        behind: int = step - 1\n'
LAST = '            behind = length - place - 1\n'
CLOSE = 'memmove(ptr_add(items, (place - index) * C_POINTER_SIZE), ptr_add(items, (place + 1) * C_POINTER_SIZE), behind * C_POINTER_SIZE)'
ANSWER = '        index = index + 1\n    return length - count\n'
SWAP = 'load_ptr(first, index * step * C_POINTER_SIZE)'
START = '    first = ptr_add(items, lo * C_POINTER_SIZE)\n'
CLEAR = 'memset(ptr_add(items, wanted * C_POINTER_SIZE), 0, (length - wanted) * C_POINTER_SIZE)'
WANTED = '            wanted = length - count + fresh\n'
FRESH = 'fresh, 1, ptr_add(items, lo * C_POINTER_SIZE))'


def altered(old, new):
    text = extract.SOURCE.read_text(encoding='utf-8')
    assert text.count(old) == 1, (old, text.count(old))
    assert old != new
    return text.replace(old, new)


def test_the_projection_is_current():
    assert (PROOF / 'slice_owners_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'slice_owners.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    (TAKE, TAKE.replace('items, lo *', 'items, (lo + 1) *')),
    (TAKE, TAKE.replace(', count *', ', (count + 1) *')),
    (TAIL, TAIL.replace('(lo + fresh)', 'lo')),
    (TAIL, TAIL.replace('(lo + count)', 'lo')),
    (TAIL, TAIL.replace('(length - lo - count)', '(length - lo)')),
    (TAIL, TAIL.replace('return length - count + fresh', 'return length + fresh')),
    (SPOT, SPOT.replace('index * step', 'index')),
    (BETWEEN, BETWEEN.replace('step - 1', 'step')),
    (LAST, LAST.replace(' - 1', '')),
    (CLOSE, CLOSE.replace('(place - index)', 'place')),
    (CLOSE, CLOSE.replace('(place + 1)', '(place + 2)')),
    (ANSWER, ANSWER.replace('length - count', 'length')),
    (SWAP, SWAP.replace('index * step', 'index')),
    (START, START.replace('lo *', '(lo + 1) *')),
    (CLEAR, CLEAR.replace('items, wanted *', 'items, (wanted + 1) *')),
    (CLEAR, CLEAR.replace('(length - wanted)', '(length - wanted - 1)')),
    (WANTED, WANTED.replace('length - count', 'length')),
    (FRESH, FRESH.replace('items, lo *', 'items, (lo + 1) *')),
])
def test_a_wrong_move_has_no_proof(old, new):
    generated = extract.translate(altered(old, new))
    assert generated != extract.translate()
    session = Session()
    session._check_source('<altered slice owners>', 'pcc.proof.slice_owners_source', generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.slice_owners')
    assert Path(error.value.path).name == 'slice_owners.py'


@pytest.mark.parametrize('old,new', [
    ('                    store_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET, 4)\n', '                    store_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET, 8)\n'),
    ('                if wanted < length:\n', '                if fresh < count:\n'),
    ('            elif count > room:\n', '            elif count > room + 8:\n'),
    ('            elif wanted > load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET):\n', '            elif fresh > load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET):\n'),
    ('lo + (count - 1) * step, count, -step, 0, gone', 'lo + count * step, count, -step, 0, gone'),
    ('        left: int = pcc_gc_release_nonterminal_tail(words, count)\n', '        left: int = pcc_gc_release_nonterminal_tail(words, count - 1)\n'),
    ('        behind = length - 1\n', '        behind = length\n'),
    ('pcc_gc_share_steps(fresh_items, 1, count, first, step)', 'pcc_gc_share_steps(fresh_items, step, count, first, 1)'),
])
def test_another_change_asks_for_a_review(old, new):
    with pytest.raises(Unsupported):
        extract.translate(altered(old, new))


def test_a_slice_has_the_places_that_range_has():
    """The premise of the theorems, for every slice of a short list."""
    import ast

    tree = ast.parse(extract.SOURCE.read_text(encoding='utf-8'))
    names = ('pcc_slice_places', '_slice_bound', '_slice_count')
    body = [node for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]).startswith('_SLICE_')]
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node.decorator_list = []
            body.append(node)
    space = {'load_i64': lambda words, at: words[at // 8], 'store_i64': lambda words, at, value: words.__setitem__(at // 8, value)}
    exec(compile(ast.Module(body, []), 'py_list.py', 'exec'), space)
    most = 2 ** 63 - 1
    bounds = (None, -most - 1, -most, *range(-8, 9), most)
    steps = (-most - 1, -most, *range(-8, 0), *range(1, 9), most)
    for length in range(7):
        for low in bounds:
            for high in bounds:
                for step in steps:
                    first = [None, None]
                    count = space['pcc_slice_places']([int(low is None), int(high is None), low or 0, high or 0, step], length, first)
                    wanted = range(*slice(low, high, step).indices(length))
                    assert (count, first[1]) == (len(wanted), step), (length, low, high, step)
                    # An insertion needs the place of an empty slice too.
                    assert first[0] == wanted.start, (length, low, high, step)
