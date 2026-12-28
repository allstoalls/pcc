"""Project where the owners of a list go when its slice changes, from py_list.py.

``pcc_list_replace_slice`` deletes a slice or gives it other items.
``_slice_owners_out`` moves the owners of the slice out and those behind it to
their new places, ``_slice_owners_swap`` does it place by place for an extended
slice that gets as many items. This translator reads from the source every
place and every number of words that they move. ``pcc_gc_share_run``, for which
``shared_run.py`` stands, writes the new items, and so does
``pcc_gc_share_steps`` for the swap.

A digest covers everything else in these functions, such as the order of the
moves, the locks and the room for the owners. After a change there, review the
projection and run this module with ``--locks``. What pcc_slice_places answers
is a premise: the slice is within the list. A test compares it with range for
every slice of a short list.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import digest, require

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/py/py_list.py'
FUNCTIONS = ('_slice_owners_out', '_slice_owners_swap', 'pcc_list_replace_slice', '_release_run_backwards',
             'pcc_slice_places', '_slice_bound', '_slice_count')
NAMES = ('length', 'lo', 'count', 'step', 'fresh', 'index', 'wanted')


def term(parent, field, place=None):
    """An expression over the numbers of the slice, which the digest then
    leaves out. ``place`` stands for the variable of that name."""
    def read(node):
        if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
            return str(node.value)
        if isinstance(node, ast.Name) and node.id in NAMES:
            return node.id
        if isinstance(node, ast.Name) and node.id == 'place' and place is not None:
            return '(' + place + ')'
        require(isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)), 'term ' + ast.unparse(node))
        left, right = read(node.left), read(node.right)
        if isinstance(node.op, ast.Sub):
            return 'monus(' + left + ', ' + right + ')'
        if isinstance(node.op, ast.Mult):
            return '(' + left + ') * (' + right + ')'
        return left + ' + ' + right
    found = read(parent[field] if isinstance(parent, list) else getattr(parent, field))
    if isinstance(parent, list):
        parent[field] = ast.Constant(0)
    else:
        setattr(parent, field, ast.Constant(0))
    return found


def words(call, index):
    """The parent of ``w`` in the argument ``w * C_POINTER_SIZE`` or ``ptr_add(items, w * C_POINTER_SIZE)``."""
    node = call.args[index]
    if isinstance(node, ast.Call):
        require(ast.unparse(node.func) == 'ptr_add' and ast.unparse(node.args[0]) == 'items', 'address ' + ast.unparse(node))
        node = node.args[1]
    require(isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and ast.unparse(node.right) == 'C_POINTER_SIZE',
            'words ' + ast.unparse(node))
    return node


def moves(node):
    require(isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == 'memmove', 'move')
    return node.value


def set_to(node, name):
    require(isinstance(node, (ast.Assign, ast.AnnAssign)), 'value of ' + name)
    target = node.targets[0] if isinstance(node, ast.Assign) else node.target
    require(ast.unparse(target) == name, 'value of ' + name)
    return node


def project(text=None):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8') if text is None else text)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS}
    require(len(functions) == len(FUNCTIONS), 'functions')
    for node in functions.values():
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    terms = {}
    out = functions['_slice_owners_out'].body
    require(isinstance(out[0], ast.If) and ast.unparse(out[0].test) == 'step == 1' and len(out[0].body) == 3, 'one run')
    first, gap, answer = out[0].body
    require(isinstance(gap, ast.If) and ast.unparse(gap.test) == 'fresh != count' and len(gap.body) == 1, 'gap')
    call = moves(first)
    require(ast.unparse(call.args[0]) == 'gone', 'gone')
    terms['run_from'], terms['run_words'] = term(words(call, 1), 'left'), term(words(call, 2), 'left')
    call = moves(gap.body[0])
    terms['tail_to'], terms['tail_from'], terms['tail_words'] = (term(words(call, index), 'left') for index in range(3))
    terms['run_length'] = term(answer, 'value')
    require(ast.unparse(out[1]) == 'index: int = 0' and isinstance(out[2], ast.While) and ast.unparse(out[2].test) == 'index < count', 'rounds')
    place, take, between, last, close, step = out[2].body
    terms['spot'] = term(set_to(place, 'place'), 'value')
    require(ast.unparse(take) == 'store_ptr(gone, index * C_POINTER_SIZE, load_ptr(items, place * C_POINTER_SIZE))', 'spot')
    terms['between'] = term(set_to(between, 'behind'), 'value')
    require(isinstance(last, ast.If) and ast.unparse(last.test) == 'index == count - 1' and len(last.body) == 1, 'last round')
    terms['last'] = term(set_to(last.body[0], 'behind'), 'value', terms['spot'])
    call = moves(close)
    terms['part_to'], terms['part_from'] = (term(words(call, index), 'left', terms['spot']) for index in range(2))
    require(ast.unparse(call.args[2]) == 'behind * C_POINTER_SIZE' and ast.unparse(step) == 'index = index + 1', 'round')
    terms['part_length'] = term(out[3], 'value')
    first, start, walk, give = functions['_slice_owners_swap'].body
    terms['swap_first'] = term(words(ast.Call(ast.Name('memmove'), [set_to(first, 'first').value], []), 0), 'left')
    require(ast.unparse(start) == 'index: int = 0' and isinstance(walk, ast.While) and ast.unparse(walk.test) == 'index < count', 'swaps')
    take, step = walk.body
    require(isinstance(take, ast.Expr) and ast.unparse(take).startswith('store_ptr(gone, index * C_POINTER_SIZE, load_ptr(first, ')
            and ast.unparse(step) == 'index = index + 1', 'swap')
    terms['swapped'] = term(words(take.value.args[2], 1), 'left')
    require(ast.unparse(give) == 'pcc_gc_share_steps(fresh_items, 1, count, first, step)', 'items of a swap')
    whole = list(ast.walk(functions['pcc_list_replace_slice']))
    sums = [node for node in whole if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == 'wanted']
    require(len(sums) == 1, 'new length')
    terms['wanted'] = term(sums[0], 'value')
    calls = [node for node in whole if isinstance(node, ast.Call)]
    share = [node for node in calls if ast.unparse(node.func) == 'pcc_gc_share_run']
    require(len(share) == 1 and ast.unparse(share[0].args[2]) == '1', 'new items')
    terms['fresh_words'], terms['fresh_to'] = term(share[0].args, 1), term(words(share[0], 3), 'left')
    clear = [node for node in whole if isinstance(node, ast.If) and ast.unparse(node.test) == 'wanted < length']
    require(len(clear) == 1 and len(clear[0].body) == 1 and not clear[0].orelse, 'free places')
    call = clear[0].body[0].value
    require(isinstance(call, ast.Call) and ast.unparse(call.func) == 'memset' and ast.unparse(call.args[1]) == '0', 'clearing')
    terms['free_from'], terms['free_words'] = term(words(call, 0), 'left'), term(words(call, 2), 'left')
    turned = [node for node in calls if ast.unparse(node.func) == '_slice_owners_out' and ast.unparse(node.args[4]) == '-step']
    require(len(turned) == 1 and ast.unparse(turned[0].args[2]) == 'lo + (count - 1) * step' and ast.unparse(turned[0].args[3]) == 'count',
            'the other end')
    return terms, {name: digest(node) for name, node in functions.items()}


LOCKS = {
    '_slice_bound': 'f9b5430b23cf5f0e7b14d1122acbab40598c880e488dde71e3d98526d19eb673',
    '_slice_count': '9df525f844777a0be681e5bfed1c8fc3c6264cf2bd717ccd6ca83870b49e7343',
    'pcc_slice_places': 'c32052df48c585f75c9e2f6213d424f7fc8e9c8b76b9d941275406307c0a70bf',
    '_slice_owners_out': '9e7b202f5787d8dae72f4f424443a5a260378c6584725ae4093f472eff291e9f',
    '_slice_owners_swap': 'da71b81b9fe980a74bd406a1cd56c4a84d209bb23daf230bb37dcec62faa12e3',
    '_release_run_backwards': 'e7f6f6a8104251333dc9ba9e55492c67e766b5bfc76a410803ceadeda862de20',
    'pcc_list_replace_slice': '5707f094f509a69fea7f850f3a23cbe630be771d3745674c0d332d09bf7eccbe',
}

TEMPLATE = '''"""The moves of the owners of a list whose slice changes, projected from py_list.py.

Generated by python -m pcc.proof.extract_slice_owners. Do not edit.
"""
from __future__ import annotations
from pcc.proof.prelude import monus
from pcc.proof.runtime import Nat
from pcc.proof.set_words import upto
from pcc.proof.shared_run_source import both


# -- a slice with step 1 --------------------------------------------------------

def gone(length: Nat, lo: Nat, count: Nat) -> list[Nat]:
    return upto({run_from}, {run_words})


def tail(length: Nat, lo: Nat, count: Nat) -> list[Nat]:
    """The places behind the slice, whose owners move."""
    return upto({tail_from}, {tail_words})


def tail_words(length: Nat, lo: Nat, count: Nat) -> Nat:
    return {tail_words}


def tail_to(lo: Nat, fresh: Nat) -> Nat:
    return {tail_to}


def fresh_to(lo: Nat) -> Nat:
    return {fresh_to}


def fresh_words(fresh: Nat) -> Nat:
    return {fresh_words}


def run_length(length: Nat, count: Nat, fresh: Nat) -> Nat:
    return {run_length}


# -- the places that are free afterwards -----------------------------------------

def wanted(length: Nat, count: Nat, fresh: Nat) -> Nat:
    return {wanted}


def free_from(length: Nat, wanted: Nat) -> Nat:
    return {free_from}


def free_words(length: Nat, wanted: Nat) -> Nat:
    return {free_words}


# -- an extended slice ----------------------------------------------------------

def spot(lo: Nat, index: Nat, step: Nat) -> Nat:
    return {spot}


def swap_first(lo: Nat) -> Nat:
    return {swap_first}


def swapped(index: Nat, step: Nat) -> Nat:
    return {swapped}


def part_to(lo: Nat, index: Nat, step: Nat) -> Nat:
    return {part_to}


def part_from(lo: Nat, index: Nat, step: Nat) -> Nat:
    return {part_from}


def between(step: Nat) -> Nat:
    return {between}


def last(length: Nat, lo: Nat, index: Nat, step: Nat) -> Nat:
    return {last}


def part_length(length: Nat, count: Nat) -> Nat:
    return {part_length}


def spots(lo: Nat, index: Nat, rounds: Nat, step: Nat) -> list[Nat]:
    """The places whose owners go, from round ``index`` on."""
    match rounds:
        case 0:
            return []
        case _:
            return [spot(lo, index, step), *spots(lo, index + 1, rounds - 1, step)]


def parts(length: Nat, lo: Nat, index: Nat, behind: Nat, step: Nat) -> list[Nat]:
    """The places whose owners move, from round ``index`` on, with ``behind`` rounds after it."""
    match behind:
        case 0:
            return upto(part_from(lo, index, step), last(length, lo, index, step))
        case _:
            return both(upto(part_from(lo, index, step), between(step)), parts(length, lo, index + 1, behind - 1, step))
'''


def translate(text=None):
    terms, digests = project(text)
    for name, value in LOCKS.items():
        require(digests[name] == value, 'review the change of ' + name + ', then run --locks')
    require(set(LOCKS) == set(digests), 'digests')
    made = TEMPLATE
    for name, value in terms.items():
        made = made.replace('{' + name + '}', value)
    return made


if __name__ == '__main__':
    if '--locks' in sys.argv:
        for name, value in project()[1].items():
            print(f"    '{name}': '{value}',")
    else:
        print(translate(), end='')
