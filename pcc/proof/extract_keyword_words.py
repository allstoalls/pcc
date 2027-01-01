"""Project the ownership mask of a vector call from py_func.py.

``_vector_bind_rest`` fills the words of the formals that got no positional
argument. It sets the bit of a word that owns its value: the value of a
keyword from a mapping, the tuple made for ``*args`` and the dictionary made
for ``**kwargs``. ``_vector_make_factories`` then sets the bits of the words
that get what a dataclass factory makes. One loop releases those words when the
call goes to the binder after all or a factory raised, and one in
``_vector_finish_owned`` when the function has returned. ``_vector_plain_defaults`` takes the place of the first function
for a call without keywords whose other formals have plain defaults: it writes
those borrowed words and leaves the mask of its caller empty.

This translator reads from the source which bit the first two loops set, which
bit and which word the others take, where each loop starts and how it
steps. A digest covers everything else in these functions, in their caller
and in the three functions that make a tuple, a dictionary and a factory's value. After a change there, review the projection and run this module with
``--locks``. A mask is a list of its set bits; it has room for them, because
a frame has at most eight words. ``named`` and ``plain`` stand for what the
kind of a formal, the lookup and the signature say, so the theorems hold for every call.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/py/py_func.py'
FUNCTIONS = ('_vector_bind_rest', '_vector_finish_owned', '_vector_call_bound',
             '_vector_rest_tuple', '_vector_rest_mapping', '_vector_plain_defaults',
             '_factory_product', '_vector_make_factories')
CONSTANTS = ('_VECTOR_FRAME_BYTES', '_VECTOR_FRAME_CAPTURES_SLOT', '_VECTOR_FRAME_ARGS_SLOT')


class Unsupported(ValueError):
    pass


def require(ok, what):
    if not ok:
        raise Unsupported('unsupported keyword word source: ' + what)


def digest(node):
    return hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()


def number(node):
    """A position as a term, over ``index``, ``given`` and numbers."""
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
        return str(node.value)
    if isinstance(node, ast.Name) and node.id in ('index', 'given'):
        return node.id
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return number(node.left) + ' + ' + number(node.right)
    raise Unsupported('unsupported keyword word source: position ' + ast.unparse(node))


def taken(parent, field):
    """The term of a position, which the digest then leaves out."""
    term = number(getattr(parent, field))
    setattr(parent, field, ast.Constant(0))
    return term


def bit(node):
    """The position ``p`` of ``1 << p``, which the runtime may spell with its intrinsic."""
    if isinstance(node, ast.Call) and ast.unparse(node.func) == 'logical_shift_left_i64' and len(node.args) == 2:
        require(ast.unparse(node.args[0]) == '1', 'bit')
        term = number(node.args[1])
        node.args[1] = ast.Constant(0)
        return term
    require(isinstance(node, ast.BinOp) and isinstance(node.op, ast.LShift) and ast.unparse(node.left) == '1', 'bit')
    return taken(node, 'right')


def word(node):
    """The position ``p`` of a frame word."""
    require(isinstance(node, ast.Call) and ast.unparse(node.func) == 'ptr_add' and len(node.args) == 2, 'word')
    offset = node.args[1]
    require(isinstance(offset, ast.BinOp) and isinstance(offset.op, ast.Mult) and isinstance(offset.left, ast.BinOp)
            and ast.unparse(offset.left.left) == '_VECTOR_FRAME_ARGS_SLOT', 'word offset')
    return taken(offset.left, 'right')


def loop(body, test, position):
    """The ``position``-th loop with this test, and the term it starts from."""
    found = [i for i, node in enumerate(body) if isinstance(node, ast.While) and ast.unparse(node.test) == test]
    require(len(found) > position and found[position] > 0, 'loop while ' + test)
    before, node = body[found[position] - 1], body[found[position]]
    require(isinstance(before, (ast.Assign, ast.AnnAssign)) and before.value is not None, 'loop start')
    target = before.target if isinstance(before, ast.AnnAssign) else before.targets[0]
    require(ast.unparse(target) == 'index', 'loop index')
    last = node.body[-1]
    require(isinstance(last, ast.Assign) and ast.unparse(last.targets[0]) == 'index', 'loop step')
    return node, taken(before, 'value'), taken(last, 'value')


def release(body, test, position):
    node, start, step = loop(body, test, position)
    checks = [item for item in node.body if isinstance(item, ast.If)]
    require(len(checks) == 1 and not checks[0].orelse and len(checks[0].body) == 1, 'release check')
    check = checks[0].test
    require(isinstance(check, ast.Compare) and isinstance(check.left, ast.BinOp)
            and isinstance(check.left.op, ast.BitAnd), 'release test')
    held = bit(check.left.right)
    call = checks[0].body[0].value
    require(isinstance(call, ast.Call) and ast.unparse(call.func) == 'pcc_gc_store_root', 'release store')
    if isinstance(call.args[0], ast.Name):
        assigned = [item for item in node.body if isinstance(item, ast.Assign)
                    and ast.unparse(item.targets[0]) == call.args[0].id]
        require(len(assigned) == 1, 'released word')
        return start, step, held, word(assigned[0].value)
    return start, step, held, word(call.args[0])


def written(body):
    """Which word the loop that writes the plain defaults writes. It goes from
    the last formal down to ``given``, and the digest has the questions that it
    asks of each. Where one has no such default, the words are empty again."""
    at, = [place for place, node in enumerate(body) if isinstance(node, ast.While)] or [0]
    node = body[at]
    require(at > 0 and ast.unparse(body[at - 1]) == 'index: int = arity' and ast.unparse(node.test) == 'index > given'
            and [ast.unparse(line) for line in node.body[:1] + node.body[2:3]] == [
                'index = index - 1', 'default = _tuple_borrow_known(defaults, index)'], 'formals from the last one')
    store = node.body[3]
    require(isinstance(store, ast.Expr) and isinstance(store.value, ast.Call), 'plain default store')
    call = store.value
    require(ast.unparse(call.func) == 'store_ptr' and len(call.args) == 3 and ast.unparse(call.args[0]) == 'frame'
            and ast.unparse(call.args[2]) == 'default', 'plain default')
    offset = call.args[1]
    require(isinstance(offset, ast.BinOp) and isinstance(offset.op, ast.Mult) and isinstance(offset.left, ast.BinOp)
            and ast.unparse(offset.left.left) == '_VECTOR_FRAME_ARGS_SLOT', 'plain default word')
    return taken(offset.left, 'right')


def making(body):
    """Where the loop over the factories starts and how it steps, the bit of a
    word that it asks for, the word it fills and the bit it sets."""
    node, start, step = loop(body, 'index < arity', 0)
    require(len(node.body) == 2 and isinstance(node.body[0], ast.If) and not node.body[0].orelse, 'factory check')
    check = node.body[0]
    require(isinstance(check.test, ast.Compare) and isinstance(check.test.left, ast.BinOp)
            and isinstance(check.test.left.op, ast.BitAnd) and ast.unparse(check.test.left.left) == 'factories', 'factory test')
    asked = bit(check.test.left.right)
    require(len(check.body) == 4 and isinstance(check.body[0], ast.Assign) and ast.unparse(check.body[0].targets[0]) == 'word', 'factory word')
    filled = word(check.body[0].value)
    last = check.body[3]
    require(isinstance(last, ast.Assign) and ast.unparse(last.targets[0]) == 'owned' and isinstance(last.value, ast.BinOp)
            and isinstance(last.value.op, ast.BitOr) and ast.unparse(last.value.left) == 'owned', 'factory bit')
    set_bit = bit(last.value.right)
    require(filled == set_bit, 'the word and the bit of a factory')
    return start, step, asked, set_bit


def project(text=None):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8') if text is None else text)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS}
    values = {ast.unparse(node.targets[0]): node.value for node in tree.body
              if isinstance(node, ast.Assign) and len(node.targets) == 1}
    require(len(functions) == len(FUNCTIONS), 'functions')
    for node in functions.values():
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    bind, finish = functions['_vector_bind_rest'].body, functions['_vector_finish_owned'].body
    filling, start, step = loop(bind, 'index < arity', 0)
    require(start == 'given', 'first formal to fill')
    owning = [node for node in ast.walk(filling) if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == 'owned']
    require(len(owning) == 1 and isinstance(owning[0].value, ast.BinOp)
            and isinstance(owning[0].value.op, ast.BitOr), 'owned bit')
    words = values.get('_VECTOR_FRAME_MAX_ARGS')
    require(isinstance(words, ast.Constant) and type(words.value) is int and 0 < words.value < 64, 'frame words')
    terms = {
        'bound': (step, bit(owning[0].value.right)),
        'refused': release(bind, 'index < arity', 1),
        'finished': release(finish, 'index < _VECTOR_FRAME_MAX_ARGS', 0),
        'written': written(functions['_vector_plain_defaults'].body),
        'made': making(functions['_vector_make_factories'].body),
        'words': words.value,
    }
    locks = {name: digest(node) for name, node in functions.items()}
    for name in CONSTANTS:
        require(name in values, name)
        locks[name] = digest(values[name])
    return terms, locks


LOCKS = {
    '_vector_finish_owned': 'b1eacf05d3712aeb1351dd75a0b83617df031279651e744b6742e1418a39d307',
    '_vector_rest_tuple': '9e88a8b447ec66a14281fe15b673365cb4966cbc0c4d5709069dea5b8efb7268',
    '_vector_rest_mapping': 'd123c1de0d5a1a5f77c4dda80187f567a68b49b3eda69fd90718d8fd61630a1e',
    '_vector_plain_defaults': 'd69e162da2f0056d90282522c69b5f8b58e122fb62573e0ac073d6b26e8135a1',
    '_factory_product': '0c7ee27c0a8cae249759e1e26e2c5ad5d69222ddb51e2811db4926905ba7157c',
    '_vector_make_factories': '9baf22fa2e39851580b3133ed35804f278e6a616fcb642bfad3e400d64b86538',
    '_vector_bind_rest': 'b226d12f715b585c3ba451fb4edeed10b205748ba7fd1f07d19c7d4269fee0d1',
    '_vector_call_bound': 'b4599ba87191005bf0c536727a3ee3659127462933549c23fedc106756b7329b',
    '_VECTOR_FRAME_BYTES': 'd1937b1346818dd9007e109eb57bce4624b9bcb060789c4d5ce4ab5e74a6b0e7',
    '_VECTOR_FRAME_CAPTURES_SLOT': '3665a31e7cefc7e4d62b864a2de16f8ac2d46f669e7695b79bdeb398cebfcfae',
    '_VECTOR_FRAME_ARGS_SLOT': 'dcce64221460ae02ade35eabf689c8afe44d59a36c7cf9a2a9db244a4284ded2',
}

WALK = '''
def {name}(owned: list[Nat], index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            if holds(owned, {held}):
                return [{word}, *{name}(owned, {step}, words - 1)]
            return {name}(owned, {step}, words - 1)


def {name}_from(given: Nat) -> Nat:
    return {start}
'''

WRITTEN = '''
def written(given: Nat, words: Nat) -> list[Nat]:
    """``words`` formals are left, and the last of them comes first."""
    match words:
        case 0:
            return []
        case _:
            return [{word}, *written(given, words - 1)]
'''

MADE = '''
def made(factory: Fn[Nat, Bool], owned: list[Nat], index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return owned
        case _:
            if factory({asked}):
                return made(factory, [{bit}, *owned], {step}, words - 1)
            return made(factory, owned, {step}, words - 1)


def made_from(given: Nat) -> Nat:
    return {start}
'''

HEADER = '''"""How a vector call binds keywords and releases them, projected from py_func.py.

Generated by python -m pcc.proof.extract_keyword_words. Do not edit.
"""
from __future__ import annotations
from pcc.proof.prelude import bor
from pcc.proof.runtime import Bool, Fn, Nat


def holds(owned: list[Nat], bit: Nat) -> Bool:
    match owned:
        case []:
            return False
        case [first, *rest]:
            return bor(bit == first, holds(rest, bit))


def bound(named: Fn[Nat, Bool], plain: Fn[Nat, Bool], index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            if named(index):
                return [{bit}, *bound(named, plain, {step}, words - 1)]
            if plain(index):
                return bound(named, plain, {step}, words - 1)
            return []
'''


def translate(text=None):
    terms, locks = project(text)
    changed = [name for name in locks if locks[name] != LOCKS.get(name)]
    require(not changed, 'changed control or owner: ' + ', '.join(changed))
    step, owned = terms['bound']
    out = [HEADER.format(bit=owned, step=step)]
    for name in ('refused', 'finished'):
        start, step, held, released = terms[name]
        out.append(WALK.format(name=name, start=start, step=step, held=held, word=released))
    out.append(WRITTEN.format(word=terms['written'].replace('index', '(given + (words - 1))')))
    start, step, asked, position = terms['made']
    out.append(MADE.format(start=start, step=step, asked=asked, bit=position))
    out.append(f'\ndef finished_words() -> Nat:\n    return {terms["words"]}\n')
    return '\n'.join(out)


if __name__ == '__main__':
    if sys.argv[1:] == ['--locks']:
        for name, value in project()[1].items():
            print(f"    '{name}': '{value}',")
    else:
        sys.stdout.write(translate())
