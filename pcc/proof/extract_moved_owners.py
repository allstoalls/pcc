"""Project where a reference goes that a builtin iterator hands over.

``pcc_tuple_of_two`` takes the caller's references to two items into a new
tuple, ``_list_take`` moves one behind the items of a list, for
``pcc_list_append_new`` the one that its caller gives away, and the makers of
map, filter, zip, enumerate and reversed move theirs into the fields of a new
iterator. The iterator field transaction retains then releases the caller's
owner, without a net change in its count. This translator reads from the
source the places that they write, the new length and the references that are
released without a tuple, and checks that publication precedes the caller's
release.

A digest covers everything else, such as the lock of the list, the room in it,
and that nobody else has the new object yet. After a change there, review the
projection and run this module with ``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import digest, require

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime/py'
FUNCTIONS = {
    'py_tuple.py': ('pcc_tuple_of_two',),
    'py_list.py': ('_list_take', 'pcc_list_append_new'),
    'py_iter.py': ('_state_give', '_state_set_int', '_adapter_new', '_map_or_zip_new', '_enumerate_new',
                   'py_filter_of', '_reverse_index', '_reversed_of'),
}
ITEMS = 'PYTUPLEOBJECT_ITEMS_OFFSET'


def calls(node, name):
    return [found for found in ast.walk(node) if isinstance(found, ast.Call) and ast.unparse(found.func) == name]


def number(value):
    """An expression over ``length``, which the digest leaves out."""
    if isinstance(value, ast.Name) and value.id == 'length':
        return 'length'
    if isinstance(value, ast.Constant) and type(value.value) is int and value.value >= 0:
        return str(value.value)
    require(isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add), 'number ' + ast.unparse(value))
    return number(value.left) + ' + ' + number(value.right)


def hide(call, index):
    call.args[index] = ast.Constant(0)


def place(offset):
    """Check the whole byte offset before hiding it from the review digest."""
    if isinstance(offset, ast.Name) and offset.id == ITEMS:
        return '0'
    error = 'place ' + ast.unparse(offset)
    require(isinstance(offset, ast.BinOp) and isinstance(offset.op, ast.Add)
            and isinstance(offset.left, ast.Name) and offset.left.id == ITEMS, error)
    displacement = offset.right
    if isinstance(displacement, ast.Name) and displacement.id == 'C_POINTER_SIZE':
        return '1'
    require(isinstance(displacement, ast.BinOp) and isinstance(displacement.op, ast.Mult)
            and isinstance(displacement.right, ast.Name) and displacement.right.id == 'C_POINTER_SIZE', error)
    index = displacement.left
    require(isinstance(index, ast.Constant) and type(index.value) is int and index.value >= 0, error)
    return str(index.value)


def fields(node, numbers):
    """The fields that a maker writes, in order."""
    found = []
    written = sorted(calls(node, '_state_give') + calls(node, '_state_set_int') + calls(node, '_adapter_store'),
                     key=lambda call: (call.lineno, call.col_offset))
    for call in written:
        require(ast.unparse(call.args[0]) == 'made', 'new iterator')
        name = ast.unparse(call.args[1])
        require(name in numbers, 'field ' + name)
        found.append(str(numbers[name]))
        hide(call, 1)
    require(found, 'fields of ' + node.name)
    return '[' + ', '.join(found) + ']'


def project(texts=None):
    functions, numbers = {}, {}
    for file, names in FUNCTIONS.items():
        text = (texts or {}).get(file)
        tree = ast.parse((RUNTIME / file).read_text(encoding='utf-8') if text is None else text)
        found = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names}
        require(len(found) == len(names), 'functions of ' + file)
        functions.update(found)
        if file == 'py_iter.py':
            for node in tree.body:
                if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]).startswith('_STATE_') and isinstance(node.value, ast.Constant):
                    numbers[ast.unparse(node.targets[0])] = node.value.value
    for node in functions.values():
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    terms = {'fields': str(numbers['_STATE_FIELDS'])}
    pair = functions['pcc_tuple_of_two']
    owners = {'first': '0', 'second': '1'}
    stores = [call for call in calls(pair, 'store_ptr')]
    require([ast.unparse(call.args[2]) for call in stores] == ['first', 'second'] and all(ast.unparse(call.args[0]) == 'pair' for call in stores),
            'items of a pair')
    terms['pair'] = '[' + ', '.join(place(call.args[1]) for call in stores) + ']'
    terms['lost'] = '[' + ', '.join(owners[ast.unparse(call.args[0])] for call in calls(pair, 'py_decref')) + ']'
    for call in stores:
        hide(call, 1)
    for call in calls(pair, 'py_decref'):
        hide(call, 0)
    take = functions['_list_take']
    into = [call for call in calls(take, 'store_ptr') if ast.unparse(call.args[2]) == 'load_ptr(item_slot, 0)']
    grown = [call for call in calls(take, 'store_i64') if ast.unparse(call.args[1]) == 'PYLISTOBJECT_LENGTH_OFFSET']
    require(len(into) == 1 and len(grown) == 1, 'taken item')
    offset = into[0].args[1]
    require(isinstance(offset, ast.BinOp) and isinstance(offset.op, ast.Mult) and ast.unparse(offset.right) == 'C_POINTER_SIZE', 'taken place')
    terms['take_to'], terms['take_length'] = number(offset.left), number(grown[0].args[2])
    hide(into[0], 1)
    hide(grown[0], 2)
    given = functions['pcc_list_append_new']
    left = [node for node in given.body if isinstance(node, ast.If)]
    require(len(left) == 1 and ast.unparse(left[0].test) == '_list_take(lst, given) == 0' and not left[0].orelse, 'given item')
    ways = {'added': [ast.unparse(node) for node in left[0].body], 'kept': [ast.unparse(node) for node in given.body]}
    release = 'py_decref(item)'
    terms['added'] = str(ways['added'].count('py_list_append(lst, item)'))
    terms['released'], terms['released_taken'] = (str(ways[way].count(release)) for way in ('added', 'kept'))
    # A release before the append could end the item.
    require(ways['added'][0] == 'py_list_append(lst, item)', 'order of the append')
    left[0].body = [node for node in left[0].body if ast.unparse(node) != release]
    given.body = [node for node in given.body if ast.unparse(node) != release]
    move = functions['_state_give']
    body = [ast.unparse(node) for node in move.body]
    require(body == [
        'pcc_gc_store_field_ptr(o, ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + field * C_POINTER_SIZE), value)',
        'py_decref(value)',
    ], 'iterator field retain then release')
    terms['iterator_added'] = str(len(calls(move, 'pcc_gc_store_field_ptr')))
    terms['iterator_released'] = str(len(calls(move, 'py_decref')))
    for name, maker in (('zip_or_map', '_map_or_zip_new'), ('enumerate', '_enumerate_new'), ('filter', 'py_filter_of'), ('reversed', '_reversed_of')):
        terms[name] = fields(functions[maker], numbers)
    return terms, {name: digest(node) for name, node in functions.items()}


LOCKS = {
    'pcc_tuple_of_two': '3c3444fda47d8c1dd9ce8d48957462f237a79c8a0f713de6c61810add48e0f1c',
    '_list_take': '86647ba348368c345efb74172c2e3da784c29f8a4d66b9c92d1c262d2707b152',
    'pcc_list_append_new': '1ab3ae3949619b0fd899858e3b0807bcc8b8afa97b6a0080fd1ec8fde82cb3d8',
    '_state_set_int': '82a99086b0f0fef5364a8fab5b52c917dfab95e414031e3536105816b6e0b4e5',
    '_adapter_new': 'e7e80d0ffe455efe0a903b8b6a3a3ea5d5e8f22ad791521aa6248d29a2c50582',
    '_state_give': 'dc97cb7addf107d886d3455b5f54f01ea7ac3c48856c3aa9fd99a648c8353db7',
    '_map_or_zip_new': '25e0e7a6cb551195c9f26ec7519d7d10621df45d41283f7877477ea6137f98e8',
    'py_filter_of': '364eea95ab8834ffee52615e1dd32fc88cd3e552745b766f3a72667f8f1f7a46',
    '_enumerate_new': '0e9d0325a3f555aa91962afe9697fcf6fc0d215e792ad00b26f7a02675ee9a13',
    '_reverse_index': 'cc068e52194f45856530a0cd4253a7d9968059b19eb978630849f1838333f53f',
    '_reversed_of': '4887c42cccafa98b8096cf9fcef3cbb6af5839add6ba44e4656f1ca55d629f0b',
}

TEMPLATE = '''"""The places of the references that a builtin iterator hands over.

Generated by python -m pcc.proof.extract_moved_owners. Do not edit.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat


def pair_places() -> list[Nat]:
    """Where pcc_tuple_of_two puts the first and the second item."""
    return {pair}


def pair_lost() -> list[Nat]:
    """Which of the two it releases when there is no tuple."""
    return {lost}


def take_to(length: Nat) -> Nat:
    """The place of a list that _list_take writes."""
    return {take_to}


def take_length(length: Nat) -> Nat:
    return {take_length}


def given_added(taken: Bool) -> Nat:
    """How many references pcc_list_append_new makes the list count."""
    return 0 if taken else {added}


def given_released(taken: Bool) -> Nat:
    """How often it releases the one of its caller."""
    return {released_taken} if taken else {released}


def iterator_added(counted: Bool) -> Nat:
    """The retaining field transaction adds the field's owner."""
    return {iterator_added} if counted else 0


def iterator_released(counted: Bool) -> Nat:
    """After publication the caller's owner is released."""
    return {iterator_released} if counted else 0


def fields() -> Nat:
    """How many fields an iterator has."""
    return {fields}


def zip_or_map_fields() -> list[Nat]:
    return {zip_or_map}


def enumerate_fields() -> list[Nat]:
    return {enumerate}


def filter_fields() -> list[Nat]:
    return {filter}


def reversed_fields() -> list[Nat]:
    return {reversed}
'''


def translate(texts=None):
    terms, digests = project(texts)
    changed = [name for name, value in digests.items() if LOCKS.get(name) != value]
    require(not changed, 'changed since the review: ' + ', '.join(changed))
    return TEMPLATE.format(**terms)


if __name__ == '__main__':
    if '--locks' in sys.argv[1:]:
        for name, value in project()[1].items():
            print(f'    {name!r}: {value!r},')
    else:
        print(translate(), end='')
