"""Project the loops that unpack into local roots, from py_tuple.py and py_iter.py.

py_unpack_into_roots retains each item of a tuple or list and keeps it in a
word of ``taken``. _zip_unpack keeps there what each iterator of a zip()
answers, and releases these owners when an iterator ends or fails. It also
holds its source tuple with a retained snapshot until each exit.
py_unpack_store_roots stores each word in its root and releases the old value
of a root whose bit is set in ``owned``. py_unpack_any_into_roots stores what
an iterator gives in empty roots and asks for one item more.

This translator reads from the source where each loop starts and how it steps,
which item it reads, which word it writes, reads and releases, which root it
writes and which bit it asks for. A digest covers everything else in the
functions, such as the order of the loops and what runs before the first.
After a change there, review the projection and run this module with
``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import bit, digest, loop, require, taken as term

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime/py'
FUNCTIONS = {
    'py_unpack_into_roots': 'py_tuple.py',
    'py_unpack_store_roots': 'py_tuple.py',
    '_zip_unpack': 'py_iter.py',
    'py_unpack_any_into_roots': 'py_iter.py',
}


EXTRA = """extra = null()
if index == count:
    extra = py_obj_iter_next(it)
failed: int = 0
if ptr_is_null(extra) != 0:
    failed = _unpack_iteration_failed()
py_decref(it)"""


def scaled(node):
    """The position ``p`` of ``p * C_POINTER_SIZE``."""
    require(isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult)
            and ast.unparse(node.right) == 'C_POINTER_SIZE', 'word offset')
    return term(node, 'left')


def call(node, name, count):
    require(isinstance(node, ast.Call) and ast.unparse(node.func) == name and len(node.args) == count, name)
    return node.args


def assigned(node, name):
    require(isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name, name)
    return node.value


def statement(node):
    require(isinstance(node, ast.Expr), 'statement')
    return node.value


def retaining(node):
    """The item a loop retains and the word that keeps it."""
    require(len(node.body) == 4, 'retaining loop')
    address = call(call(assigned(node.body[0], 'item'), 'pcc_gc_load_ptr', 2)[1], 'ptr_add', 2)[1]
    if ast.unparse(address).startswith('PYTUPLEOBJECT_ITEMS_OFFSET + '):
        address = address.right
    item = scaled(address)
    require(ast.unparse(statement(node.body[1])) == 'py_incref(item)', 'one new owner')
    place = call(statement(node.body[2]), 'store_ptr', 3)
    require(ast.unparse(place[0]) == 'taken' and ast.unparse(place[2]) == 'item', 'kept item')
    return item, scaled(place[1])


def storing(node):
    """The root a loop changes, the word it reads on each path and the bit."""
    require(len(node.body) == 3 and isinstance(node.body[1], ast.If), 'storing loop')
    root = scaled(call(assigned(node.body[0], 'root'), 'load_ptr', 2)[1])
    choice = node.body[1]
    test = choice.test
    require(isinstance(test, ast.Compare) and isinstance(test.left, ast.BinOp)
            and isinstance(test.left.op, ast.BitAnd), 'owned test')
    held = bit(test.left.right)
    require(len(choice.body) == 1 and len(choice.orelse) == 1, 'storing paths')
    taking = call(statement(choice.body[0]), 'pcc_gc_store_root_take', 2)
    plain = call(statement(choice.orelse[0]), 'store_ptr', 3)
    words = [scaled(call(value, 'load_ptr', 2)[1]) for value in (taking[1], plain[2])]
    require(words[0] == words[1], 'the same word on both paths')
    return root, words[0], held


def stepping(node):
    """The iterator that a loop over a zip steps, the word that keeps its
    item, the step, and how the loop goes back and which word it releases
    when an iterator has no item."""
    require(len(node.body) == 4 and isinstance(node.body[1], ast.If) and not node.body[1].orelse, 'stepping loop')
    address = call(assigned(node.body[0], 'item'), '_adapter_step', 1)[0]
    address = call(call(address, 'pcc_gc_load_ptr', 2)[1], 'ptr_add', 2)[1]
    require(ast.unparse(address).startswith('PYTUPLEOBJECT_ITEMS_OFFSET + '), 'iterator')
    iterator = scaled(address.right)
    ending = node.body[1].body
    require(len(ending) == 5 and ast.unparse(ending[0]) == 'ended: int = index', 'position without an item')
    require(ast.unparse(ending[-2]) == 'py_decref(its)', 'release the source snapshot after item cleanup')
    release = ending[1]
    require(isinstance(release, ast.While) and ast.unparse(release.test) == 'index > 0'
            and len(release.body) == 2, 'releasing loop')
    down = assigned(release.body[0], 'index')
    require(isinstance(down, ast.BinOp) and isinstance(down.op, ast.Sub) and ast.unparse(down.left) == 'index',
            'step down')
    back = term(down, 'right')
    dropped = scaled(call(call(statement(release.body[1]), 'py_decref', 1)[0], 'load_ptr', 2)[1])
    place = call(statement(node.body[2]), 'store_ptr', 3)
    require(ast.unparse(place[0]) == 'taken' and ast.unparse(place[2]) == 'item', 'kept item')
    return iterator, scaled(place[1]), term(node.body[3], 'value'), back, dropped


def giving(body):
    """The root that gets an item of an iterator, where the loop starts and
    how it steps, then how the function ends: its answer when the iterator
    failed, when items are missing, when there is no other item and when there
    is one, and how often it releases that one."""
    node, first, step = loop(body, 'index < count', 0)
    require(len(node.body) == 4 and ast.unparse(node.body[0]) == 'item = py_obj_iter_next(it)'
            and ast.unparse(node.body[1]) == 'if ptr_is_null(item) != 0:\n    break', 'iterator loop')
    place = call(statement(node.body[2]), 'store_ptr', 3)
    require(ast.unparse(place[1]) == '0' and ast.unparse(place[2]) == 'item', 'given item')
    root = call(place[0], 'load_ptr', 2)
    require(ast.unparse(root[0]) == 'roots', 'roots')
    rest = body[body.index(node) + 1:]
    require(ast.unparse(ast.Module(rest[:5], [])) == EXTRA, 'item after the last')
    answers = []
    for test, last in zip(rest[5:8], ('failed != 0', 'index < count', 'ptr_is_null(extra) != 0')):
        require(isinstance(test, ast.If) and ast.unparse(test.test) == last and not test.orelse
                and isinstance(test.body[-1], ast.Return), 'answer after ' + last)
        answers.append(str(ast.literal_eval(test.body[-1].value) == 0))
    answers.append(str(ast.literal_eval(rest[-1].value) == 0))
    drops = [item for item in rest[8:] if ast.unparse(item) == 'py_decref(extra)']
    mentions = [item for item in ast.walk(ast.Module(rest[5:], [])) if isinstance(item, ast.Name) and item.id == 'extra']
    require(len(mentions) == len(drops) + 1, 'uses of the item after the last')
    return scaled(root[1]), first, step, answers, len(drops)


def definition(text, name):
    found = [node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef) and node.name == name]
    require(len(found) == 1, name)
    if ast.get_docstring(found[0]) is not None:
        found[0].body = found[0].body[1:]
    return found[0]


def source(name):
    return (RUNTIME / FUNCTIONS[name]).read_text(encoding='utf-8')


def project(changed=None):
    """The terms of each loop and the digest of each function; ``changed``
    has other source text for some of the functions."""
    nodes = {name: definition((changed or {}).get(name) or source(name), name) for name in FUNCTIONS}
    terms = {}
    node = nodes['py_unpack_into_roots']
    kinds = [item for item in node.body if isinstance(item, ast.If) and ast.unparse(item.test) == 'tag == PY_TYPE_TUPLE']
    require(len(kinds) == 1 and len(kinds[0].orelse) == 1, 'kinds of source')
    listed = kinds[0].orelse[0]
    require(isinstance(listed, ast.If) and ast.unparse(listed.test) == 'tag == PY_TYPE_LIST', 'list source')
    begins = [item for item in node.body if isinstance(item, ast.AnnAssign) and ast.unparse(item.target) == 'index']
    require(len(begins) == 1 and node.body.index(begins[0]) + 1 == node.body.index(kinds[0]), 'first index')
    terms['first'] = term(begins[0], 'value')
    for name, body in (('tuple', kinds[0].body), ('list', listed.body)):
        loops = [item for item in body if isinstance(item, ast.While)]
        require(len(loops) == 1 and ast.unparse(loops[0].test) == 'index < count', 'retaining loop')
        item, place = retaining(loops[0])
        terms[name] = (item, place, term(loops[0].body[-1], 'value'))
    last, begin, step = loop(nodes['py_unpack_store_roots'].body, 'index < count', 0)
    terms['store'] = (begin, step, *storing(last))
    zipped = nodes['_zip_unpack']
    steps = [item for item in zipped.body if isinstance(item, ast.While)]
    require(len(steps) == 1 and ast.unparse(steps[0].test) == 'index < count', 'zip loop')
    begins = zipped.body[zipped.body.index(steps[0]) - 1]
    require(isinstance(begins, ast.AnnAssign) and ast.unparse(begins.target) == 'index', 'first iterator')
    terms['zip'] = (term(begins, 'value'), *stepping(steps[0]))
    terms['any'] = giving(nodes['py_unpack_any_into_roots'].body)
    return terms, {name: digest(node) for name, node in nodes.items()}


LOCKS = {
    'py_unpack_into_roots': '0de3dc7de1d65aa0561218d88340907303cd67d8f01105effb43270fd6bee6e1',
    'py_unpack_store_roots': '42d2cd91b5719e69cd6e2f3e5de31afa5533f5d8e57c392d82169cc868c4ff2c',
    '_zip_unpack': 'f97f6219b527810592815395b749bfca2b83ecef783a6d42d982888644ba4ec5',
    'py_unpack_any_into_roots': 'c920bc3b2fc805f4dc887141ac23196d5c8b4a0d06307d5d068d7d46662ac81c',
}

HEADER = '''"""The loops that unpack into local roots, projected from py_tuple.py and py_iter.py.

Generated by python -m pcc.proof.extract_unpack_roots. Do not edit.
"""
from __future__ import annotations
from pcc.proof.prelude import bor, monus
from pcc.proof.runtime import Bool, Nat


def holds(owned: list[Nat], bit: Nat) -> Bool:
    match owned:
        case []:
            return False
        case [first, *rest]:
            return bor(bit == first, holds(rest, bit))
'''

WALK = '''
def {name}(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [{position}, *{name}({step}, words - 1)]
'''

RELEASED = '''
def released(owned: list[Nat], index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            if holds(owned, {held}):
                return [{root}, *released(owned, {step}, words - 1)]
            return released(owned, {step}, words - 1)


def retain_from() -> Nat:
    return {first}


def store_from() -> Nat:
    return {begin}
'''

DROPPED = '''
def zip_from() -> Nat:
    return {first}


def dropped_word(index: Nat) -> Nat:
    return {position}


def zip_dropped(index: Nat) -> list[Nat]:
    match index:
        case 0:
            return []
        case _:
            return [dropped_word(index - {back}), *zip_dropped(index - {back})]
'''


GIVEN = '''
def given_from() -> Nat:
    return {first}


def unpacked(stored: Nat, count: Nat, extra: Bool, failed: Bool) -> Bool:
    if failed:
        return {answers[0]}
    if stored < count:
        return {answers[1]}
    if not extra:
        return {answers[2]}
    return {answers[3]}


def extra_owners(stored: Nat, count: Nat, extra: Bool, failed: Bool) -> Nat:
    if not extra:
        return 0
    if failed:
        return 1
    if stored < count:
        return 1
    return monus(1, {drops})
'''


def translate(changed=None):
    terms, locks = project(changed)
    differ = [name for name in locks if locks[name] != LOCKS.get(name)]
    require(not differ, 'changed control or owner: ' + ', '.join(differ))
    out = [HEADER]
    first, *zipped, back, position = terms['zip']
    for kind, (item, place, step) in (('tuple', terms['tuple']), ('list', terms['list']), ('zip', zipped)):
        out.append(WALK.format(name=kind + '_items', position=item, step=step))
        out.append(WALK.format(name=kind + '_words', position=place, step=step))
    begin, step, root, word, held = terms['store']
    out.append(WALK.format(name='stored_words', position=word, step=step))
    out.append(WALK.format(name='stored_roots', position=root, step=step))
    out.append(RELEASED.format(held=held, root=root, step=step, first=terms['first'], begin=begin))
    out.append(DROPPED.format(first=first, position=position, back=back))
    root, first, step, answers, drops = terms['any']
    out.append(WALK.format(name='given_roots', position=root, step=step))
    out.append(GIVEN.format(first=first, answers=answers, drops=drops))
    return '\n'.join(out)


if __name__ == '__main__':
    if sys.argv[1:] == ['--locks']:
        for name, value in project()[1].items():
            print(f"    '{name}': '{value}',")
    else:
        sys.stdout.write(translate())
