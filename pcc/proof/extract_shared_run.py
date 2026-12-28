"""Project the places and the owners that ``pcc_gc_share_run`` makes, from py_obj.py.

Copies of whole lists and tuples go through this function: ``count`` items,
``times`` times one after the other, into new room. This translator reads from
the source which item each round takes, at which place it starts, how it steps
from one copy to the next, and how many references are counted for them at
once. ``pcc_gc_share_steps`` does it one time, with steps between the items or
between their places. ``_list_extend_numbers`` writes the small ints of a range, or
the bytes of a bytes object, words that own nothing, behind the items of a list.
``_count_more_alone`` has to ask what ``pcc_gc_retain_alone`` asks, in the same
order, for which ``lone_reader.py`` stands.

A digest covers everything else in these functions and in those that call
them: that the items are counted before a place holds them, that the caller
has the lock of their list or a tuple, and that the room is long enough and is
published afterwards. After a change there, review the projection and run this
module with ``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import digest, require

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime/py'
FUNCTIONS = {
    'py_obj.py': ('pcc_gc_retain_alone', '_count_more_alone', 'pcc_gc_share_run', 'pcc_gc_share_steps'),
    'py_list.py': ('_list_concat_gc0', '_list_snapshot_gc0', '_list_slice_gc0', '_list_extend_locked', '_list_extend_numbers'),
    'py_tuple.py': ('_tuple_from_list', 'py_tuple_from_splat', 'py_tuple_concat', 'py_tuple_repeat', '_tuple_new_or_raise',
                    '_tuple_track_if_needed'),
    'py_tuple_slice.py': ('py_tuple_slice',),
}
#: What the names of the source are in the terms.
NAMES = {'index': 'index', 'length': 'length', 'place': 'place', 'count': 'count', 'times': 'times', 'more': 'more', 'step': 'step', 'out_step': 'out_step'}


def term(parent, field):
    """A sum of names and numbers, which the digest then leaves out."""
    def read(node):
        if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
            return str(node.value)
        if isinstance(node, ast.Name) and node.id in NAMES:
            return NAMES[node.id]
        require(isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mult)), 'term ' + ast.unparse(node))
        if isinstance(node.op, ast.Mult):
            require(isinstance(node.left, ast.Name) and isinstance(node.right, ast.Name), 'product ' + ast.unparse(node))
            return read(node.left) + ' * ' + read(node.right)
        return read(node.left) + ' + ' + read(node.right)
    found = read(getattr(parent, field))
    setattr(parent, field, ast.Constant(0))
    return found


def the(nodes, what):
    found = list(nodes)
    require(len(found) == 1, what)
    return found[0]


def assigned(body, name):
    return the((node for node in body if isinstance(node, (ast.Assign, ast.AnnAssign))
                and ast.unparse(node.targets[0] if isinstance(node, ast.Assign) else node.target) == name), 'step of ' + name)


def offset(call, place):
    """The word ``w`` of an argument ``w * C_POINTER_SIZE``."""
    node = call.args[place]
    require(isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and ast.unparse(node.right) == 'C_POINTER_SIZE',
            'place ' + ast.unparse(node))
    return node


def project(texts=None):
    texts = texts or {}
    functions = {}
    for name, wanted in FUNCTIONS.items():
        tree = ast.parse(texts.get(name) or (RUNTIME / name).read_text(encoding='utf-8'))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in wanted:
                functions[node.name] = node
                if ast.get_docstring(node) is not None:
                    node.body = node.body[1:]
        require(all(item in functions for item in wanted), 'functions of ' + name)
    terms = {}
    one, more = functions['pcc_gc_retain_alone'], functions['_count_more_alone']
    require(ast.unparse(one.body[0]) == 'if pcc_gc_counts_alone() == 0:\n    return 0', 'gate')
    for name, node in (('one', one), ('more', more)):
        store = node.body[-2]
        require(isinstance(store, ast.Expr) and ast.unparse(store.value.func) == 'store_i64', 'count of ' + name)
        terms[name] = term_of(store.value, 2)
    require([ast.dump(node) for node in one.body[1:]] == [ast.dump(node) for node in more.body], 'the same questions')
    run = functions['pcc_gc_share_run']
    walk = the((node for node in run.body if isinstance(node, ast.While)), 'run')
    require(ast.unparse(run.body[run.body.index(walk) - 1]) == 'index: int = 0' and ast.unparse(walk.test) == 'index < count', 'first item')
    require(ast.unparse(walk.body[0]).startswith('value = load_ptr(items, '), 'item')
    terms['item'] = term(offset(walk.body[0].value, 1), 'left')
    terms['step'] = term(assigned(walk.body, 'index'), 'value')
    terms['first'] = term(assigned(walk.body, 'place'), 'value')
    fill = the((node for node in walk.body if isinstance(node, ast.While)), 'copies')
    require(ast.unparse(assigned(walk.body, 'filled')) == 'filled: int = 0' and ast.unparse(fill.test) == 'filled < times'
            and ast.unparse(assigned(fill.body, 'filled')) == 'filled = filled + 1', 'number of copies')
    require(ast.unparse(fill.body[0]).startswith('store_ptr(out, ') and ast.unparse(fill.body[0].value.args[2]) == 'value', 'copy')
    terms['stored'] = term(offset(fill.body[0].value, 1), 'left')
    terms['next'] = term(assigned(fill.body, 'place'), 'value')
    count = the((node for node in ast.walk(walk) if isinstance(node, ast.While) and node is not walk and node is not fill), 'owners')
    require(ast.unparse(count) == 'while owned < times:\n    py_incref(value)\n    owned = owned + 1', 'one count for each copy')
    steps = functions['pcc_gc_share_steps']
    walk = the((node for node in steps.body if isinstance(node, ast.While)), 'steps')
    require(ast.unparse(steps.body[steps.body.index(walk) - 1]) == 'index: int = 0' and ast.unparse(walk.test) == 'index < count'
            and ast.unparse(assigned(walk.body, 'index')) == 'index = index + 1', 'each step')
    require(ast.unparse(walk.body[0]).startswith('value = load_ptr(items, '), 'item of a step')
    terms['step_from'] = term(offset(walk.body[0].value, 1), 'left')
    store = walk.body[-2]
    require(ast.unparse(store).startswith('store_ptr(out, ') and ast.unparse(store.value.args[2]) == 'value', 'place of a step')
    terms['step_to'] = term(offset(store.value, 1), 'left')
    walks = [node for node in ast.walk(functions['_list_extend_numbers']) if isinstance(node, ast.While)
             and ast.unparse(node.test) == 'index < count']
    require(len(walks) == 2, 'numbers')
    for walk, to, small in zip(walks, ('byte_to', 'number_to'), ('tag_int(load_i8(data, index) & 255)', 'tag_int(start + index * step)')):
        store, step = walk.body
        require(ast.unparse(step) == 'index = index + 1' and ast.unparse(store).startswith('store_ptr(items, ')
                and ast.unparse(store.value.args[2]) == small, 'a small int')
        terms[to] = term(offset(store.value, 1), 'left')
    return terms, {name: digest(node) for name, node in functions.items()}


def term_of(call, place):
    holder = ast.Expr(call.args[place])
    found = term(holder, 'value')
    call.args[place] = holder.value
    return found


LOCKS = {
    'pcc_gc_retain_alone': '2716f62c8e45ad27fc9845b6187a1c12c51f8236692b2adcf4fc771a3f28f466',
    '_count_more_alone': 'd3bac12cad170a6c4cf25b12d032ea56fd0af9f10085cd16a7ac0874cf051487',
    'pcc_gc_share_run': '6d7aaebe60b74b631da66d74f4c1748fa5050c87f969f31cd1c8bbc523f30ca6',
    'pcc_gc_share_steps': 'e086d05f4a62c617f05c18894f02ea916fb50678f6777af6070137dbd0bc3f67',
    '_list_concat_gc0': '128a76eed66ef253d39c0e17031c1ed9854709832e7b18413033e416f74547da',
    '_list_snapshot_gc0': 'ffde3307c8aa204de1a3cb5fca23763bb4c45585a5b71e9112587b5d94bdf946',
    '_list_slice_gc0': 'd5f1c46452151d8eccea5e8c6995d2396fe37cca99099b48615e8fad0f2d0dca',
    '_list_extend_locked': '91c64f1e117ae510fd3b123e7c9703311cb5f310e6331eb98b0d0ac22336cd84',
    '_list_extend_numbers': '5be5f725083e229230cc8fa90298ad55a83556c1d87a96d58f44fc1f3c8d83b5',
    '_tuple_track_if_needed': 'dfcf32956dece01092a761f21f832ea320f763ac5d1a64da4a2869b15a77d494',
    'py_tuple_from_splat': '302d0d99109638d790b9cfaba4cc20667e90991bb84f140c3a7f8844cd037411',
    '_tuple_from_list': '12699fdd513cb2494cdcfdeeed9c4b624f461cf773d6804a06e0ea20fcbc552d',
    'py_tuple_concat': '8d97e53d1ac16acb14425cb6ade9737634673e6ad46da5dc15e2c97276c37685',
    '_tuple_new_or_raise': '7a08b8a6c49bd22c62f601f9e66ce86f5e04db4d3305a60e7bf5d3d678832d07',
    'py_tuple_repeat': 'c63f337805b9c408c00bd9062d61e6acfe46a5a8d385ddbd69862014297160e7',
    'py_tuple_slice': '5fdc00d7b311da6f55f9f402a0284b51333939c8ffd481f418b2c3528efbfa35',
}

TEMPLATE = '''"""The places and owners of a shared run, projected from py_obj.py.

Generated by python -m pcc.proof.extract_shared_run. Do not edit.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat


def one_more(immortal: Bool, count: Nat) -> Nat:
    """What pcc_gc_retain_alone leaves in the count of an object."""
    if immortal:
        return count
    return {one}


def more_at_once(immortal: Bool, count: Nat, more: Nat) -> Nat:
    """What _count_more_alone leaves there."""
    if immortal:
        return count
    return {more}


def item_of(index: Nat) -> Nat:
    return {item}


def step_from(index: Nat, step: Nat) -> Nat:
    """The word that a round of pcc_gc_share_steps reads."""
    return {step_from}


def step_to(index: Nat, out_step: Nat) -> Nat:
    """And the one that it writes."""
    return {step_to}


def number_to(length: Nat, index: Nat) -> Nat:
    """The place that a round of _list_extend_numbers writes."""
    return {number_to}


def byte_to(length: Nat, index: Nat) -> Nat:
    """The same for the bytes of a bytes object."""
    return {byte_to}


def copies(place: Nat, count: Nat, times: Nat) -> list[Nat]:
    """The places that get one item, from the first one on."""
    match times:
        case 0:
            return []
        case _:
            return [{stored}, *copies({next}, count, times - 1)]


def both(first: list[Nat], second: list[Nat]) -> list[Nat]:
    match first:
        case []:
            return second
        case [head, *rest]:
            return [head, *both(rest, second)]


def places(index: Nat, items: Nat, count: Nat, times: Nat) -> list[Nat]:
    """The places that ``items`` items get, from the one at ``index`` on."""
    match items:
        case 0:
            return []
        case _:
            return both(copies({first}, count, times), places({step}, items - 1, count, times))
'''


def translate(texts=None):
    terms, digests = project(texts)
    for name, value in LOCKS.items():
        require(digests[name] == value, 'review the change of ' + name + ', then run --locks')
    require(set(LOCKS) == set(digests), 'digests')
    text = TEMPLATE
    for name, value in terms.items():
        text = text.replace('{' + name + '}', value)
    return text


if __name__ == '__main__':
    if '--locks' in sys.argv:
        for name, value in project()[1].items():
            print(f"    '{name}': '{value}',")
    else:
        print(translate(), end='')
