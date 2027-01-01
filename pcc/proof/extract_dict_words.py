"""Project the owners in the words of a whole-dict copy or merge, from py_dict.py.

``_dict_keep_run`` copies an entry of a source to the next word, with one new
owner of its key and one of its value; ``_dict_keep_keys`` does so for keys
alone, and ``_dict_value_words`` gives each of those an owner of one value.
``_dict_put_run`` moves the owners of a new key's word into the tables of a
dict and clears the word. For a key that the dict has it swaps the word's
value with the table's. ``_dict_drop_run`` releases what the words still have.
The exact merge's cursor counts physical positions, skipping as many live
entries as the fast path has already committed.

This translator reads from the source which word each loop reads and writes
and how it steps, and requires that all fields of an entry go through that one
word. A digest covers everything else in these functions and in those that
call them, such as the order in which they run and the locks. After a change
there, review the projection and run this module with ``--locks``.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.extract_keyword_words import digest, require
from pcc.proof.extract_set_words import inside, one_loop, spot, stepped, term

SOURCE = Path(__file__).resolve().parents[1] / 'runtime/py/py_dict.py'
LOOPS = ('_dict_keep_run', '_dict_keep_keys', '_dict_value_words', '_dict_put_run', '_dict_drop_run')
CALLERS = ('_dict_keep_entries', '_dict_index_entries', '_dict_take_tables', '_dict_fill_alone', '_dict_release_is_quiet',
           '_dict_put_words', '_dict_fromkeys_plain', '_dict_update_plain',
           '_dict_slot_update_rooted', '_dict_slot_update_exact')
KEY, VALUE, HASH = 'DICTENTRY_KEY_OFFSET', 'DICTENTRY_VALUE_OFFSET', 'DICTENTRY_HASH_OFFSET'


def word_of(node, name, base, counter):
    """The number of the word in ``name = ptr_add(base, number * DICTENTRY_SIZE)``."""
    require(isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name and isinstance(node.value, ast.Call)
            and ast.unparse(node.value.func) == 'ptr_add' and ast.unparse(node.value.args[0]) == base, 'word ' + name)
    offset = node.value.args[1]
    require(isinstance(offset, ast.BinOp) and ast.unparse(offset.right) == 'DICTENTRY_SIZE', 'place of ' + name)
    return term(offset, 'left', counter)


def says(nodes, *texts):
    """These statements, in this order, and no other."""
    require([ast.unparse(node) for node in nodes] == list(texts), 'statements ' + '; '.join(texts))


def key_words(walk):
    """The word that a kept key goes to, and the next."""
    body = inside(walk, 'ptr_is_null(key) == 0')
    require(len(body) == 4, 'one new owner of a key')
    says(body[:1], 'py_incref(key)')
    hashed = ast.unparse(body[1].value.args[1]).removesuffix(' * 16')
    stored = ast.unparse(body[2].value.args[1]).removesuffix(' * 16 + 8')
    place = spot(ast.parse(stored, mode='eval').body, 'count')
    require(hashed == stored, 'the hash beside its key')
    says(body[1:3], f'store_i64(words, {hashed} * 16, load_i64(entry, {HASH}))', f'store_ptr(words, {stored} * 16 + 8, key)')
    for item, text in ((body[1], 'count * 16'), (body[2], 'count * 16 + 8')):
        item.value.args[1] = ast.parse(text, mode='eval').body
    return place, stepped(body[3], 'count')


def project(text=None):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8') if text is None else text)
    functions = {node.name: node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in LOOPS + CALLERS}
    require(len(functions) == len(LOOPS + CALLERS), 'functions')
    for node in functions.values():
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
    terms = {}

    body = inside(one_loop(functions['_dict_keep_run']), 'ptr_is_null(key) == 0 and ptr_is_null(value) == 0')
    require(len(body) == 7, 'one new owner of a key and one of a value')
    says(body[:2], 'py_incref(key)', 'py_incref(value)')
    says(body[3:6], f'store_i64(word, {HASH}, load_i64(entry, {HASH}))', f'store_ptr(word, {KEY}, key)',
         f'store_ptr(word, {VALUE}, value)')
    terms['keep'] = (word_of(body[2], 'word', 'out', 'count'), stepped(body[6], 'count'))

    terms['keys'] = key_words(one_loop(functions['_dict_keep_keys']))

    body = one_loop(functions['_dict_value_words']).body
    require(len(body) == 6, 'one new owner of the value')
    says(body[1:2], 'py_incref(value)')
    read = ast.unparse(body[3].value.args[2].args[1]).removesuffix(' * 16 + 8')
    says(body[2:5], f'store_i64(entry, {HASH}, load_i64(keys, {read} * 16))',
         f'store_ptr(entry, {KEY}, load_ptr(keys, {read} * 16 + 8))', f'store_ptr(entry, {VALUE}, value)')
    given = spot(ast.parse(read, mode='eval').body, 'index')
    body[2].value.args[2].args[1] = body[3].value.args[2].args[1] = ast.Constant(0)
    terms['value'] = (given, word_of(body[0], 'entry', 'entries', 'index'), stepped(body[5], 'index'))

    walk = one_loop(functions['_dict_put_run'])
    says(walk.body[1:2], f'key = load_ptr(word, {KEY})')
    held = inside(walk, 'place >= 0')
    says(held[1:-1], 'old = load_ptr(field, 0)',
         f'if _dict_release_is_quiet(old) == 0 and ptr_eq(old, load_ptr(word, {VALUE})) == 0:\n    break',
         f'store_ptr(field, 0, load_ptr(word, {VALUE}))', f'store_ptr(word, {VALUE}, old)')
    new = inside(walk, '!place >= 0', 'place == -1 and load_i64(insert_slot, 0) >= 0')
    says(new[2:6], f'store_ptr(entry, {KEY}, key)', f'store_ptr(entry, {VALUE}, load_ptr(word, {VALUE}))',
         f'store_ptr(word, {KEY}, null())', f'store_ptr(word, {VALUE}, null())')
    terms['put'] = (word_of(walk.body[0], 'word', 'words', 'index'), stepped(new[-1], 'index'), stepped(held[-1], 'index'))

    walk = one_loop(functions['_dict_drop_run'])
    says(walk.body[1:-1], f'key = load_ptr(word, {KEY})', f'value = load_ptr(word, {VALUE})',
         f'store_ptr(word, {KEY}, null())', f'store_ptr(word, {VALUE}, null())', 'py_decref(value)', 'py_decref(key)')
    terms['drop'] = (word_of(walk.body[0], 'word', 'words', 'index'), stepped(walk.body[-1], 'index'))
    loops = [n for n in ast.walk(functions['_dict_slot_update_exact']) if isinstance(n, ast.While)]
    require(len(loops) == 2 and ast.unparse(loops[1].test) == 'size == expected and position < used',
            'live merge cursor')
    scan = loops[1].body
    says(scan[2:5], f'if ptr_is_null(load_ptr(entry, {KEY})) != 0:\n    continue',
         'if skip > 0:\n    skip = skip - 1\n    continue', f'hash_value = load_i64(entry, {HASH})')
    terms['resume'] = (word_of(scan[0], 'entry', 'entries', 'position'), stepped(scan[1], 'position'))
    return terms, {name: digest(node) for name, node in functions.items()}


LOCKS = {
    '_dict_keep_run': '66df69860cd1e5b31d0681e16cba2e6e3d754cc5d34bb6ce171f6f8dc07e9f8c',
    '_dict_keep_entries': '5d0d1853c33a5979e2109bda50ce5ca69390de3ddf859fa74b7e74997bf10578',
    '_dict_keep_keys': 'ed84711d0a3666a49c05cc46c3e9843ed5331096c24dc3b08f77de64e33e9a50',
    '_dict_value_words': '016e3d1b5c06a43f46c242ddbfa588a1c0c4f5988532b43d5c10aa763378cc25',
    '_dict_fromkeys_plain': 'c147558df118c12105e4e7aa00b7a6ab909fc60ccf0c5ee62bd46e60ebb6d56b',
    '_dict_index_entries': 'db06c349378d331a1cd50637ed9ae9fa7a838761d8053c72eb20410e2d7059bf',
    '_dict_take_tables': '10f74cd94a5027a508a80f8e9cfdd0697cc4f5379d6617bbac0c05262914f205',
    '_dict_fill_alone': '5d5c4147d2270a5ca75a08e4f6c0744170190eeed889944c58b3c7ea82e51ba4',
    '_dict_release_is_quiet': '6fce9edf409f88667263c0fda8b3705d582037449fd56170262dc8a3769f8408',
    '_dict_put_run': 'd251d84ef223d03b6fd5470ec2837ff555f810420ee2d40e301e64d78bdf66e3',
    '_dict_put_words': '9509c04d344d848c6f713861aadd60de0f0258170068f8c8a685913a7e2a5dc9',
    '_dict_drop_run': '3aa9b9cf1a4d50021ae6a2ce2cc969b9ab02ea8dd02cbd1b921fb646c87f0120',
    '_dict_update_plain': '7048ca47ee4cf6c01d8d7438908039e4f2d3243cf58e7a995e7b7cfc535ea99a',
    '_dict_slot_update_exact': 'd83c7e9d668cd5b9d1ae96000e909fc2c8a70cbca6f197e15762cba987507c4f',
    '_dict_slot_update_rooted': '3c5285e26f0d1517c0170eca4531a065f930e759e0d62a50cbcb92e85033ea5f',
}

TEMPLATE = '''"""The words of a whole-dict copy or merge, projected from py_dict.py.

Generated by python -m pcc.proof.extract_dict_words. Do not edit.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Fate(Data):
    """What _dict_put_run does with a word."""


@dataclass(frozen=True)
class New(Fate):
    """Its key is new in the dict, which gets both owners."""


@dataclass(frozen=True)
class Held(Fate):
    """The dict has its key: the two values change places."""


@dataclass(frozen=True)
class Left(Fate):
    """The run did not come to it, or only an ``__eq__`` can tell."""


def remaining(takes: list[Bool], index: Nat, skip: Nat) -> list[Nat]:
    """Physical positions the live cursor reads for a fixed occupancy."""
    match takes:
        case []:
            return []
        case [first, *rest]:
            if first:
                match skip:
                    case 0:
                        return [{resume[0]}, *remaining(rest, {resume[1]}, 0)]
                    case _:
                        return remaining(rest, {resume[1]}, skip - 1)
            return remaining(rest, {resume[1]}, skip)


def kept(takes: list[Bool], index: Nat) -> list[Nat]:
    match takes:
        case []:
            return []
        case [first, *rest]:
            if first:
                return [{keep[0]}, *kept(rest, {keep[1]})]
            return kept(rest, index)


def kept_keys(takes: list[Bool], index: Nat) -> list[Nat]:
    match takes:
        case []:
            return []
        case [first, *rest]:
            if first:
                return [{keys[0]}, *kept_keys(rest, {keys[1]})]
            return kept_keys(rest, index)


def valued_from(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [{value[0]}, *valued_from({value[2]}, words - 1)]


def valued_to(index: Nat, words: Nat) -> list[Nat]:
    match words:
        case 0:
            return []
        case _:
            return [{value[1]}, *valued_to({value[2]}, words - 1)]


def table_keys(fates: list[Fate], index: Nat) -> list[Nat]:
    """The words whose owner of a key the tables get, which are cleared."""
    match fates:
        case []:
            return []
        case [first, *rest]:
            match first:
                case New():
                    return [{put[0]}, *table_keys(rest, {put[1]})]
                case Held():
                    return table_keys(rest, {put[2]})
                case Left():
                    return table_keys(rest, index + 1)


def table_values(fates: list[Fate], index: Nat) -> list[Nat]:
    """The words whose owner of a value the tables get."""
    match fates:
        case []:
            return []
        case [first, *rest]:
            match first:
                case New():
                    return [{put[0]}, *table_values(rest, {put[1]})]
                case Held():
                    return [{put[0]}, *table_values(rest, {put[2]})]
                case Left():
                    return table_values(rest, index + 1)


def replaced(fates: list[Fate], index: Nat) -> list[Nat]:
    """The words that get the owner of a value that the tables had."""
    match fates:
        case []:
            return []
        case [first, *rest]:
            match first:
                case New():
                    return replaced(rest, {put[1]})
                case Held():
                    return [{put[0]}, *replaced(rest, {put[2]})]
                case Left():
                    return replaced(rest, index + 1)


def released_keys(fates: list[Fate], index: Nat) -> list[Nat]:
    """The words whose owner of a key _dict_drop_run releases."""
    match fates:
        case []:
            return []
        case [first, *rest]:
            match first:
                case New():
                    return released_keys(rest, {drop[1]})
                case Held():
                    return [{drop[0]}, *released_keys(rest, {drop[1]})]
                case Left():
                    return [{drop[0]}, *released_keys(rest, {drop[1]})]


def released_values(fates: list[Fate], index: Nat) -> list[Nat]:
    """The words whose owner of a value, their own or a replaced one, it releases."""
    match fates:
        case []:
            return []
        case [first, *rest]:
            match first:
                case New():
                    return released_values(rest, {drop[1]})
                case Held():
                    return [{drop[0]}, *released_values(rest, {drop[1]})]
                case Left():
                    return [{drop[0]}, *released_values(rest, {drop[1]})]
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
