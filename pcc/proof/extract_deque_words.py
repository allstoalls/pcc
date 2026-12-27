"""Project what the entries of py_deque.py do with the words of a deque.

A deque's items are the words from ``first`` to ``end`` of a list, each with
one owner. The entries put an owner into a word, take one out of a word, or
move a run of words, and then set the two bounds anew.

This translator reads from the source which words these are and what the
bounds become. A digest covers everything else in the functions, such as the
branches, the order of the steps, the locks and what is released. After a
change there, review the projection and run this module with ``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import digest, require

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/py/py_deque.py'
NAMES = {'first', 'end', 'size', 'more', 'spare', 'start', 'moved', 'place', 'index', 'room'}
OTHERS = ('_first', '_count_change', '_clear_room', '_release_words', 'py_deque_new', 'py_deque_len',
          'py_deque_changes', '_place', '_no_place', 'py_deque_item', 'py_deque_set', 'py_deque_reverse',
          'py_deque_delete', '_take_words')
CHANGERS = ('_lock_with_room', 'py_deque_push', 'py_deque_pop', 'py_deque_delete_checked', 'py_deque_insert',
            'py_deque_search_plain',
            'py_deque_rotate', 'py_deque_items', 'py_deque_extend', 'py_deque_replace')


def number(node):
    """A word number as a term."""
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
        return str(node.value)
    if isinstance(node, ast.Name) and node.id == '_ITEMS':
        return '2'
    if isinstance(node, ast.Name) and node.id in NAMES:
        return node.id
    operators = {ast.Add: '+', ast.Sub: '', ast.FloorDiv: '//'}
    require(isinstance(node, ast.BinOp) and type(node.op) in operators, 'word ' + ast.unparse(node))
    right = number(node.right)
    require(isinstance(node.right, (ast.Name, ast.Constant)) or isinstance(node.op, ast.Add)
            or isinstance(node.right, ast.BinOp) and isinstance(node.right.op, ast.FloorDiv), 'grouping')
    if isinstance(node.op, ast.Sub):
        return 'monus(' + number(node.left) + ', ' + right + ')'
    return number(node.left) + ' ' + operators[type(node.op)] + ' ' + right


def term(parent, field):
    """The term of a word number, which the digest then leaves out."""
    found = number(getattr(parent, field))
    setattr(parent, field, ast.Constant(0))
    return found


def offset(parent, field):
    """The word ``w`` of the offset ``w * 8``."""
    node = getattr(parent, field)
    require(isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and ast.unparse(node.right) == '8',
            'offset ' + ast.unparse(node))
    return term(node, 'left')


class Argument:
    """The place of one argument of a call."""

    def __init__(self, call, index):
        self.call, self.index = call, index

    @property
    def value(self):
        return self.call.args[self.index]

    @value.setter
    def value(self, node):
        self.call.args[self.index] = node


def calls(body, name, *arguments):
    """The calls ``name(a, b, ...)`` in statements, by the text of some of
    their arguments; None stands for any."""
    found = [node for statement in body for node in ast.walk(statement)
             if isinstance(node, ast.Call) and ast.unparse(node.func) == name
             and all(want is None or ast.unparse(node.args[index]) == want for index, want in enumerate(arguments))]
    require(len(found) == 1, name + ' ' + repr(arguments))
    return found[0]


def put(body, words, value):
    return offset(Argument(calls(body, 'store_ptr', words, None, value), 1), 'value')


def taken(body, words, target):
    found = [node for node in body if isinstance(node, (ast.Assign, ast.AnnAssign))
             and ast.unparse(node.targets[0] if isinstance(node, ast.Assign) else node.target) == target]
    require(len(found) == 1 and ast.unparse(found[0].value.func) == 'load_ptr'
            and ast.unparse(found[0].value.args[0]) == words, 'taken word')
    return offset(Argument(found[0].value, 1), 'value')


def first_after(body, words='items'):
    tagged = calls(body, 'store_ptr', words, '0').args[2]
    require(isinstance(tagged, ast.Call) and ast.unparse(tagged.func) == 'tag_int', 'first item')
    return term(Argument(tagged, 0), 'value')


def end_after(body, owner='core'):
    return term(Argument(calls(body, 'store_i64', owner, 'PYLISTOBJECT_LENGTH_OFFSET'), 2), 'value')


def moved(body, target, source):
    """Where a run of words goes, whence, and how many they are."""
    call = calls(body, 'memmove')
    result = []
    for index, words in enumerate((target, source)):
        place = call.args[index]
        if isinstance(place, ast.Name):
            require(place.id == words, 'moved words')
            result.append('0')
            continue
        require(isinstance(place, ast.Call) and ast.unparse(place.func) == 'ptr_add'
                and ast.unparse(place.args[0]) == words, 'moved words')
        result.append(offset(Argument(place, 1), 'value'))
    result.append(offset(Argument(call, 2), 'value'))
    return tuple(result)


def branch(body, test, other=False, which=0, among=1):
    found = [item for item in body if isinstance(item, ast.If) and ast.unparse(item.test) == test]
    require(len(found) == among, 'branch ' + test)
    return found[which].orelse if other else found[which].body


def loop(body):
    found = [item for item in body if isinstance(item, ast.While)]
    require(len(found) == 1, 'loop')
    return found[0].body


def assigned(body, name):
    found = [item for item in body if isinstance(item, (ast.Assign, ast.AnnAssign))
             and ast.unparse(item.targets[0] if isinstance(item, ast.Assign) else item.target) == name]
    require(len(found) == 1, 'value of ' + name)
    return term(found[0], 'value')


def project(text=None):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8') if text is None else text)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    require(set(OTHERS + CHANGERS) | {'_raise'} == set(functions), 'functions')
    for node in functions.values():
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    found = {}
    body = loop(functions['_lock_with_room'].body)
    found['slide'] = (assigned(body, 'start'), assigned(branch(body, 'front != 0', which=1, among=2), 'start'),
                      *moved(body, 'target', 'items'), first_after(body, 'target'), end_after(body))
    body = functions['py_deque_push'].body
    side = branch(body, 'front != 0')
    full = branch(side, 'full != 0')
    found['push_front'] = (assigned(side, 'first'), put(side, 'items', 'value'), first_after(side),
                           taken(full, 'items', 'leaving'), end_after(full))
    side = branch(body, 'front != 0', True)
    full = branch(side, 'full != 0')
    found['push_back'] = (put(side, 'items', 'value'), taken(full, 'items', 'leaving'), first_after(full),
                          end_after([item for item in side if not isinstance(item, ast.If)]))
    body = functions['py_deque_pop'].body
    side = branch(body, 'front != 0')
    found['pop_front'] = (taken(side, 'items', 'value'), first_after(side))
    side = branch(body, 'front != 0', True)
    found['pop_back'] = (taken(side, 'items', 'value'), end_after(side))
    walk = loop(functions['py_deque_search_plain'].body)
    found['search'] = (taken(walk, 'items', 'item'), assigned(walk, 'index'))
    body = functions['py_deque_delete_checked'].body
    leaves = taken(body, 'items', 'leaving')
    side = branch(body, 'place - first < end - place')
    found['delete_near'] = (leaves, *moved(side, 'items', 'items'), first_after(side))
    side = branch(body, 'place - first < end - place', True)
    found['delete_far'] = (leaves, *moved(side, 'items', 'items'), end_after(side))
    body = functions['py_deque_insert'].body
    side = branch(body, 'front != 0')
    found['insert_front'] = (put(side, 'items', 'value'), first_after(side))
    side = branch(body, 'front != 0', True)
    found['insert'] = (assigned(side, 'place'), *moved(side, 'items', 'items'), put(side, 'items', 'value'),
                       end_after(side))
    body = branch(loop(functions['py_deque_rotate'].body), 'room >= moved')
    side = branch(body, 'front != 0')
    found['rotate_front'] = (*moved(side, 'items', 'items'), first_after(side), end_after(side))
    side = branch(body, 'front != 0', True)
    found['rotate_back'] = (*moved(side, 'items', 'items'), first_after(side), end_after(side))
    body = branch(loop(functions['py_deque_items'].body), 'size <= load_i64(result, PYLISTOBJECT_CAPACITY_OFFSET)')
    walk = loop(body)
    found['items'] = (taken(walk, 'items', 'value'), put(walk, 'words', 'value'), assigned(walk, 'index'),
                      end_after(body, 'result'))
    body = functions['py_deque_extend'].body
    side = branch(body, 'front != 0')
    walk = loop(side)
    stored = calls(walk, 'store_ptr', 'items')
    read = stored.args[2]
    require(isinstance(read, ast.Call) and ast.unparse(read.func) == 'load_ptr'
            and ast.unparse(read.args[0]) == 'words', 'extending word')
    found['extend_front'] = (offset(Argument(stored, 1), 'value'), offset(Argument(read, 1), 'value'),
                             assigned(walk, 'index'), first_after(side))
    side = branch(body, 'front != 0', True)
    found['extend_back'] = (*moved(side, 'items', 'words'), end_after(side))
    body = functions['py_deque_replace'].body
    found['replace'] = (first_after(body, 'fresh'), end_after(body))
    return found, {name: digest(node) for name, node in functions.items()}


LOCKS = {
    '_raise': '1a5c6513b5eebcccc36fd1cd7e2802c043f5c1fb5a721951a5a1ceee5f613084',
    '_first': '190b51554e1f0ef37e1fa2177fe2994769a29264ff380f3ea2452db5371c8755',
    '_count_change': '031780e875423970a11bf94e8213441beff9b974d3199368130177b68297c7be',
    '_clear_room': '9db648ae2c9c77571375e6eb3cac1e09a992acab37fcedd891ae560276d9b3b3',
    '_release_words': 'ecf6a3937bdcabc4a9414bcba07a54387c5bc78cbe294670c3bc58f4bdac4d16',
    'py_deque_new': '512b7df4afb0a4a88ae9a5ee24ae40677bae2274db2964ba6ff4a3ce1e2f5acc',
    '_lock_with_room': '687c7af2ce25b1849daa07b540ad0a8b912c92c1b77c923883565fcd72993183',
    'py_deque_push': 'f7dfbf4b0199fe4d168c155fe9cf9af0b8c77bb9e6627f688c259361a7862471',
    'py_deque_pop': '324191abcb9117aeb6600a9ba84ea2247c58b78905cfdc1a5d1fbe8fbaad24aa',
    'py_deque_len': '764355c8cf7d1c431cbfcf5af637a2e593e4102f8a8c68aa27f0a4efc20132bf',
    'py_deque_changes': '15cc1dc4141ba85889e667a6108a5b6a64748d63e7de85b79a6e93b007f1354b',
    '_place': '107885e863ed3a0646fc3addbd269904d1104d93992b1cc15e10b366b6fe693a',
    '_no_place': '78e298514a77f30c5049424883560e09438ed5e9b763a244790caff5ba776f79',
    'py_deque_item': '84c044d4ce4fab03334cc87724d99ade3d27894349568fe7d87c03368e919468',
    'py_deque_set': 'f7163658c086d9307e8c563806bc40e6a79eb472be22b460ab685679a947d690',
    'py_deque_search_plain': 'a7b0a5aaae4855b8c3f32d3b6389ed51ebc87509d510c3332d8aee3634ec4865',
    'py_deque_delete': '3a5cbbfaa12afc19c67a92bf6d956b4349a27ee45482811a797d470984e47963',
    'py_deque_delete_checked': 'e25b272bc20eb5b5b4b4207d0cdb8456dfc1387b77f62bf5b7e25918a0f23d6e',
    'py_deque_insert': '8603e56b027241973cb435bdf31d46699dfbdd2c388cf1015cc1797feabd522f',
    'py_deque_rotate': '0955f39db87d497430ad4dd077b6f242d61b64219c26b704ba34bd441df68f67',
    'py_deque_reverse': '35967228e19d1518748c750111b4e48b4a3f4440cc8d1965b0dfc2cc5fe041e4',
    'py_deque_items': '6b379dd2349954ce3839ab3bf90cb9db3260ec414ce816fbd0c293bd6f9a1d89',
    '_take_words': '2f5de64412d8df7247b5fbf55254c0a4eab3476d24c08c4c56b71dc6eec59a99',
    'py_deque_extend': '4ba17c0052464934480b5038dca7f220fbd767ec31ed012e33985ec51b662f7f',
    'py_deque_replace': '361b99221ba0d44263709b44c5d8bd99c26523c978be460405a2f309ac7d7558',
}


def lines(found):
    """Each term as a function of the numbers in it, in the order of NAMES."""
    order = ('first', 'end', 'size', 'more', 'spare', 'start', 'moved', 'place', 'index')
    parts = {
        'slide': 'back_start front_start to from count first end',
        'push_front': 'step put first leaves end',
        'push_back': 'put leaves first end',
        'pop_front': 'leaves first',
        'pop_back': 'leaves end',
        'delete_near': 'leaves to from count first',
        'delete_far': 'leaves to from count end',
        'insert_front': 'put first',
        'insert': 'place to from count put end',
        'rotate_front': 'to from count first end',
        'rotate_back': 'to from count first end',
        'items': 'from to step end',
        'search': 'from step',
        'extend_front': 'to from step first',
        'extend_back': 'to from count end',
        'replace': 'first end',
    }
    result = []
    for entry, names in parts.items():
        terms = found[entry]
        require(len(terms) == len(names.split()), 'parts of ' + entry)
        for name, text in zip(names.split(), terms):
            used = {node.id for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Name)} - {'monus'}
            require(used <= set(order), 'numbers of ' + entry)
            arguments = ', '.join(argument + ': Nat' for argument in order if argument in used)
            result.append(f'def {entry}_{name}({arguments}) -> Nat:\n    return {text}\n')
    return '\n\n'.join(result)


HEAD = '''"""What the entries of py_deque.py do with words, projected from it.

Generated by python -m pcc.proof.extract_deque_words. Do not edit.
"""
from __future__ import annotations
from pcc.proof.prelude import monus
from pcc.proof.runtime import Nat


'''


def translate(text=None):
    found, locks = project(text)
    differ = [name for name in locks if locks[name] != LOCKS.get(name)]
    require(not differ, 'changed control or owner: ' + ', '.join(differ))
    return HEAD + lines(found)


if __name__ == '__main__':
    if sys.argv[1:] == ['--locks']:
        for name, value in project()[1].items():
            print("    '%s': '%s'," % (name, value))
    else:
        sys.stdout.write(translate())
