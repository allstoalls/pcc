"""Project the owners in the words of the set operations, from py_set.py.

``_set_keep_run`` and ``_set_keep_array`` give a key one owner in the next
word. ``_set_put_run`` moves the owner of a new key into the table of a set
and clears its word. ``_set_drop_words`` releases what the words still have.

This translator reads from the source which word each loop reads, writes and
clears and how it steps. A digest covers everything else in these functions
and in those that call them, such as the order in which they run and the
locks. After a change there, review the projection and run this module with
``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import digest, require

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/py/py_set.py'
LOOPS = ('_set_keep_run', '_set_keep_array', '_set_put_run', '_set_drop_words')
CALLERS = ('_set_plain_find', '_set_keep_keys', '_set_keep_items', '_set_put_words', '_set_of_words', '_set_binary_plain',
           '_set_source_length', '_set_keep_room',
           '_set_keep_source', '_set_of_plain', 'py_set_from_static_items', '_set_update_plain', '_set_call_plain', '_set_snapshot_plain')


def spot(node, counter):
    """A word number over ``counter``, as a term over ``index``."""
    if isinstance(node, ast.Name) and node.id == counter:
        return 'index'
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
        return str(node.value)
    require(isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add), 'word ' + ast.unparse(node))
    return spot(node.left, counter) + ' + ' + spot(node.right, counter)


def term(parent, field, counter):
    """The term of a word number, which the digest then leaves out."""
    found = spot(getattr(parent, field), counter)
    setattr(parent, field, ast.Constant(0))
    return found


def key_word(node, counter):
    """The word ``w`` of the offset ``w * 16 + 8`` of its key."""
    require(isinstance(node, ast.BinOp) and ast.unparse(node.right) == '8' and isinstance(node.left, ast.BinOp)
            and ast.unparse(node.left.right) == '16', 'key of a word')
    return term(node.left, 'left', counter)


def hash_word(node, counter):
    require(isinstance(node, ast.BinOp) and ast.unparse(node.right) == '16', 'hash of a word')
    return term(node, 'left', counter)


def called(node, name, first):
    """The arguments of ``name(first, ...)``."""
    value = node.value if isinstance(node, (ast.Expr, ast.Assign, ast.AnnAssign)) else node
    require(isinstance(value, ast.Call) and ast.unparse(value.func) == name
            and ast.unparse(value.args[0]) == first, name + ' of ' + first)
    return value.args


def stepped(node, counter):
    require(isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == counter, 'step of ' + counter)
    return term(node, 'value', counter)


def keeping(body):
    """The word that gets an owner, and the next word."""
    require(len(body) == 4 and ast.unparse(body[0]) == 'py_incref(key)', 'one new owner')
    hashed = hash_word(called(body[1], 'store_i64', 'words')[1], 'count')
    stored = called(body[2], 'store_ptr', 'words')
    require(ast.unparse(stored[2]) == 'key', 'kept key')
    place = key_word(stored[1], 'count')
    require(place == hashed, 'the hash beside its key')
    return place, stepped(body[3], 'count')


def inside(node, *path):
    """The statements at a path of tests below a loop."""
    body = node.body
    for test in path:
        found = [item for item in body if isinstance(item, ast.If) and ast.unparse(item.test) == test.lstrip('!')]
        require(len(found) == 1, 'branch ' + test)
        body = found[0].orelse if test.startswith('!') else found[0].body
    return body


def one_loop(function):
    loops = [node for node in ast.walk(function) if isinstance(node, ast.While)]
    require(len(loops) == 1, 'loop')
    return loops[0]


def project(text=None):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8') if text is None else text)
    functions = {node.name: node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in LOOPS + CALLERS}
    require(len(functions) == len(LOOPS + CALLERS), 'functions')
    for node in functions.values():
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    terms = {}
    walk = one_loop(functions['_set_keep_run'])
    terms['keep'] = keeping(inside(walk, 'ptr_is_null(key) == 0 and ptr_eq(key, dummy) == 0',
                                   'status != 0 and has == wanted', '!count >= room'))
    walk = one_loop(functions['_set_keep_array'])
    read = called(walk.body[0], 'load_ptr', 'items')
    require(isinstance(read[1], ast.BinOp) and ast.unparse(read[1].right) == '8', 'item of a source')
    item = term(read[1], 'left', 'count')
    terms['list'] = (item, *keeping(walk.body[4:]))
    walk = one_loop(functions['_set_put_run'])
    read = key_word(called(walk.body[0], 'load_ptr', 'words')[1], 'index')
    hashed = hash_word(called(walk.body[1], 'load_i64', 'words')[1], 'index')
    require(read == hashed, 'the hash beside its key')
    decided = inside(walk, 'place != capacity')
    cleared = [node for node in inside(walk, 'place != capacity', 'place < 0')
               if ast.unparse(node).startswith('store_ptr(words, ')]
    require(len(cleared) == 1 and ast.unparse(cleared[0].value.args[2]) == 'null()', 'cleared word')
    clear = key_word(cleared[0].value.args[1], 'index')
    terms['put'] = (read, clear, stepped(decided[-1], 'index'))
    dropping = functions['_set_drop_words'].body
    walk = one_loop(functions['_set_drop_words'])
    begin = dropping[dropping.index(walk) - 1]
    require(isinstance(begin, ast.AnnAssign) and ast.unparse(begin.target) == 'index'
            and ast.unparse(walk.test) == 'index < count' and len(walk.body) == 2, 'dropping loop')
    first = term(begin, 'value', 'index')
    released = called(called_once(walk.body[0]), 'load_ptr', 'words')
    terms['drop'] = (first, key_word(released[1], 'index'), stepped(walk.body[1], 'index'))
    return terms, {name: digest(node) for name, node in functions.items()}


def called_once(node):
    require(isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
            and ast.unparse(node.value.func) == 'py_decref' and len(node.value.args) == 1, 'released word')
    return node.value.args[0]


LOCKS = {
    '_set_plain_find': '57308068a7781215d69f3336ce7e81d77a2ab919ea5721dc7a6580dad9eba93a',
    '_set_keep_run': '93188919406fa10a15dfbfd32c8e58d33a005fc5d0afbd092b90a4d10d4f5464',
    '_set_keep_keys': '433fd59da8682629a69e132fc183d94b5b9c88822e81fa00a834596dd360da29',
    '_set_keep_array': 'bc22683e931c604840a3b8d818265f3ef1bf695f86ed20259fea81ddc83c96b4',
    '_set_keep_items': '5f3c5c4cddd1f78142be61900eccc8c9e5a4d033ae49ba80c9b3f821cb598934',
    '_set_put_run': '9efb0765be2d03d98a5a61ac698a5e0f03b49c585c6bdcc632ac3c9179a8b089',
    '_set_put_words': 'ec37edb7fd711302e86587d71a4936a38686a47fad79aed2a52bb746e5785cc3',
    '_set_drop_words': 'f99675104b3a0f94d81268a425d2dacde3da8f3b8ba70e4bcae8f58d3ffb1828',
    '_set_of_words': '3880af2c22397b181a6752040fabac37ca907f843a46cfc514c4719a5053c8fa',
    '_set_binary_plain': '79bdce0f1f148f2b90efe0e5a194808ef659aaed9baeeeec177a028773c5084a',
    '_set_source_length': '6df01ac7b88f37b2edb9b8e9ee3fc36e39ef150e287babe542dcbef2f4c2b394',
    '_set_keep_room': '1c0c010b300cd2feae66511df68ca6c2d7b306fd5bf4d9c64f6b7aa38b9c96f3',
    '_set_keep_source': 'adb1a3cd42f0b158c68e2c4d82856bb217df0823c0595e86a0145f7506316a2a',
    '_set_of_plain': '608a4bf3b2cf41006013c86d58ac2f809cd4c29e33095f30f6d50669cc968106',
    'py_set_from_static_items': '03218b35f85185edeccb788c1d3f63232573505d6c8c76c72a933fdc62f7897e',
    '_set_update_plain': 'b0d8f9cd77ed9c6f9d8551cc8c7595698f685ebe78476bb4b9946488d9a4bd60',
    '_set_call_plain': '59e48076e55446b015bb5912dc494e9870aab2834ba87809a2849d156cd9e45c',
    '_set_snapshot_plain': '1d32853ded17e56ae6108ee960457277df5ff251de5678ca46daca42b1e38daf',
}

TEMPLATE = '''"""The words of the set operations, projected from py_set.py.

Generated by python -m pcc.proof.extract_set_words. Do not edit.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat


def kept(takes: list[Bool], index: Nat) -> list[Nat]:
    match takes:
        case []:
            return []
        case [first, *rest]:
            if first:
                return [{keep[0]}, *kept(rest, {keep[1]})]
            return kept(rest, index)


def kept_next(takes: list[Bool], index: Nat) -> Nat:
    match takes:
        case []:
            return index
        case [first, *rest]:
            if first:
                return kept_next(rest, {keep[1]})
            return kept_next(rest, index)


def listed_items(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [{list[0]}, *listed_items({list[2]}, words - 1)]


def listed_words(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [{list[1]}, *listed_words({list[2]}, words - 1)]


def put(news: list[Bool], index: Nat) -> list[Nat]:
    match news:
        case []:
            return []
        case [first, *rest]:
            if first:
                return [{put[0]}, *put(rest, {put[2]})]
            return put(rest, {put[2]})


def cleared(news: list[Bool], index: Nat) -> list[Nat]:
    match news:
        case []:
            return []
        case [first, *rest]:
            if first:
                return [{put[1]}, *cleared(rest, {put[2]})]
            return cleared(rest, {put[2]})


def drop_from() -> Nat:
    return {drop[0]}


def dropped(news: list[Bool], index: Nat) -> list[Nat]:
    match news:
        case []:
            return []
        case [first, *rest]:
            if first:
                return dropped(rest, {drop[2]})
            return [{drop[1]}, *dropped(rest, {drop[2]})]
'''


def translate(text=None):
    terms, locks = project(text)
    differ = [name for name in locks if locks[name] != LOCKS.get(name)]
    require(not differ, 'changed control or owner: ' + ', '.join(differ))
    return TEMPLATE.format(**terms)


if __name__ == '__main__':
    if sys.argv[1:] == ['--locks']:
        for name, value in project()[1].items():
            print("    '%s': '%s'," % (name, value))
    else:
        sys.stdout.write(translate())
