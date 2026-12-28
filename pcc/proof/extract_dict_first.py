"""Read how a dict looks for a key at the first two places of its probe order, and in its rounds.

``python -m pcc.proof.extract_dict_first`` reads ``_dict_probe_fast0``,
``_dict_key_is_there`` and a round of ``_dict_probe_rounds`` of
``py_dict.py``, ``py_str_eq``, and how ``pcc_memcmp`` compares 4 to 7 bytes, and prints ``pcc/proof/dict_first_source.py``.
A test repeats this.

This translator is trusted. It knows the conditions and statements below by
their text and refuses any other.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "py_dict.py"
STRINGS = "py_str_accessors.py"
MEMORY = "freestanding_mem_str.py"


class Unsupported(Exception):
    pass


#: What each condition says of the table, the entry at the first place, and the two texts.
ATOMS = {
    "capacity > 0": "room",
    "capacity <= 0": "(not room)",
    "ptr_is_null(indices) == 0": "indices",
    "ptr_is_null(indices) != 0": "(not indices)",
    "ptr_is_null(entries) == 0": "entries",
    "ptr_is_null(entries) != 0": "(not entries)",
    "ix >= 0": "placed(ix)",
    "ix == -1": "free(ix)",
    "ix == -2": "removed(ix)",
    "ix < load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)": "used",
    "ix < entries_used": "used",
    "load_i64(entry, DICTENTRY_HASH_OFFSET) == hash_val": "hashed",
    "load_i64(entries, entry_off + DICTENTRY_HASH_OFFSET) == hash_val": "hashed",
    "kind != 3": "(not name(kind))",
    "kind == 3": "name(kind)",
    "kind == 1": "number(kind)",
    "kind != 2": "(not string(kind))",
    "kind == _KEY_HASHED": "other(kind)",
    # _dict_plain_key_eq_locked: 1, 0, or -1 where only code of the program can tell.
    "alike > 0": "alike",
    "alike < 0": "unsure",
    "ptr_eq(entry_key, key) != 0": "same",
    "ptr_is_null(entry_key) == 0": "filled",
    "ptr_is_null(entry_key) != 0": "(not filled)",
    "is_tagged_int(entry_key) != 0": "tagged",
    "entry_tagged == 0": "(not tagged)",
    "load_i32(entry_key, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR": "(not text)",
    "load_i32(entry_key, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR": "text",
    "load_i64(entry_key, PYSTROBJECT_BYTE_LEN_OFFSET) != length": "(not long)",
    "load_i64(entry_key, PYSTROBJECT_BYTE_LEN_OFFSET) == raw_length": "long",
    "length == 0": "empty",
    "raw_length == 0": "empty",
    "_memcmp(ptr_add(entry_key, PYSTROBJECT_DATA_OFFSET), text, length) == 0": "bytes",
    "_memcmp(ptr_add(entry_key, PYSTROBJECT_DATA_OFFSET), key, raw_length) == 0": "bytes",
    "py_str_eq(entry_key, key) != 0": "equal_texts(same, filled, long, empty, bytes)",
    # py_str_eq itself.
    "ptr_eq(a, b) != 0": "same",
    "ptr_is_null(a) != 0": "(not filled)",
    "ptr_is_null(b) != 0": "False",
    "la != lb": "(not long)",
    "la == 0": "empty",
}
#: A round that comes after none with a tombstone. The first two rounds are made: ``capacity`` is not negative there.
FIRST_ROUND = {"first_tombstone >= 0": False, "first_tombstone < 0": True}
#: Assignments that name a part of the table, by the function they stand in.
NAMES = {
    "capacity: int = load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)", "indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)",
    "entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)", "entries_used: int = load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)",
    "entry = ptr_add(entries, ix * DICTENTRY_SIZE)",
    "mask: int = capacity - 1", "perturb: int = hash_val", "j: int = hash_val & mask", "probes: int = 0", "first_tombstone: int = -1",
    "ix: int = load_i64(indices, j * 8)", "entry_off: int = ix * DICTENTRY_SIZE",
    "entry_key = load_ptr(entries, entry_off + DICTENTRY_KEY_OFFSET)", "entry_tagged: int = is_tagged_int(entry_key)",
    "text = key", "length: int = raw_length", "la: int = load_i64(a, PYSTROBJECT_BYTE_LEN_OFFSET)",
    "lb: int = load_i64(b, PYSTROBJECT_BYTE_LEN_OFFSET)", "da = ptr_add(a, PYSTROBJECT_DATA_OFFSET)", "db = ptr_add(b, PYSTROBJECT_DATA_OFFSET)",
    "first_tombstone = j", "alike: int = _dict_plain_key_eq_locked(entry_key, key, 0)",
}
#: The text of a str key where it is not given as bytes.
OF_A_STR = "if kind != 3:\n    text = ptr_add(key, PYSTROBJECT_DATA_OFFSET)\n    length = load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET)"
NEXT_ROUND = ["perturb = _perturb_shift5(perturb)", "j = j * 5 + perturb + 1 & mask", "probes = probes + 1"]
FIRST_PLACE = "ix: int = load_i64(indices, j * 8)"
#: The first look goes on to the place of the second round, as NEXT_ROUND does with the hash as ``perturb``.
GOES_ON = """if {test}:
    j = j * 5 + _perturb_shift5(hash_val) + 1 & mask
    ix = load_i64(indices, j * 8)"""
#: Its question about the entry at the first place.
OTHER = {"load_i64(entries, ix * DICTENTRY_SIZE + DICTENTRY_HASH_OFFSET) != hash_val": "(not hashed)"}
LOOP = "while probes < capacity + 16"
THERE = "_dict_key_is_there(load_ptr(entry, DICTENTRY_KEY_OFFSET), key, kind, raw_length) != 0"
AGAIN = "return _dict_probe_rounds(d, key, kind, hash_val, insert_slot, raw_length)"
#: The branches of ``pcc_memcmp`` before its loop over the bytes: 8 bytes and more, and then these.
TWO_WORDS = (
    "if load_i32(lhs, 0) == load_i32(rhs, 0) and load_i32(lhs, size - 4) == load_i32(rhs, size - 4):\n    return 0"
)
#: What a return, or a store to ``insert_slot``, stands for.
WHERE = {"-1": "Nowhere()", "first_tombstone": "Tombstone()", "j": "First()"}
RESULTS = {"ix": "Entry()", "-1": "Missing()", "-3": "Ask()"}


def functions_of(root, name):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        return {item.name: item for item in ast.parse(handle.read(), name).body if isinstance(item, ast.FunctionDef)}


def statements(function):
    body = function.body
    return body[1:] if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) else body


def condition(node, calls):
    text = ast.unparse(node)
    if text in calls:
        return calls[text]
    if text in ATOMS:
        return ATOMS[text]
    if isinstance(node, ast.BoolOp):
        word = " and " if isinstance(node.op, ast.And) else " or "
        return "(" + word.join(condition(value, calls) for value in node.values) + ")"
    raise Unsupported(text)


def outcome(body, answer, calls, last, slot=None):
    """What the statements come to, as a checked expression. ``last`` is what follows them, given the slot."""
    if not body:
        return last(slot)
    head, rest = body[0], body[1:]
    text = ast.unparse(head)
    if text in NAMES or text == OF_A_STR:
        return outcome(rest, answer, calls, last, slot)
    if text.startswith("store_i64(insert_slot, 0, "):
        return outcome(rest, answer, calls, last, WHERE[text[len("store_i64(insert_slot, 0, "):-1]])
    if isinstance(head, ast.Return):
        return answer(head.value, slot)
    if isinstance(head, ast.If):
        def after(new):
            return outcome(rest, answer, calls, last, new)
        test = ast.unparse(head.test)
        if test in FIRST_ROUND:
            return outcome(head.body if FIRST_ROUND[test] else head.orelse, answer, calls, after, slot)
        taken = outcome(head.body, answer, calls, after, slot)
        other = outcome(head.orelse, answer, calls, after, slot)
        return f"({taken} if {condition(head.test, calls)} else {other})"
    if isinstance(head, ast.While) and text.startswith(LOOP + ":") and not head.orelse:
        if [ast.unparse(line) for line in head.body[-3:]] != NEXT_ROUND or ast.unparse(rest[0]) != "return -1" or len(rest) != 1:
            raise Unsupported(text[-200:])
        return outcome(head.body[:-3], answer, calls, lambda new: f"Both(Later(), {new})", slot)
    raise Unsupported(text)


def result(value, slot):
    return f"Both({RESULTS[ast.unparse(value)]}, {slot})"


def first_answer(value, slot):
    if "return " + ast.unparse(value) == AGAIN:
        return "again"
    return f"Both(second, {result(value, slot)})"


def looked_at(function):
    """The first look without its step to the second place, and the question before that step."""
    *start, tables, last = statements(function)
    if not isinstance(tables, ast.If) or len(tables.body) != 3 or not isinstance(tables.body[2], ast.If):
        raise Unsupported(function.name)
    inner = tables.body[2]
    index = next((index for index, line in enumerate(inner.body) if ast.unparse(line).endswith("ix = load_i64(indices, j * 8)")), 0)
    step = inner.body[index]
    if (index == 0 or ast.unparse(inner.body[index - 1]) != FIRST_PLACE
            or ast.unparse(step) != GOES_ON.format(test=ast.unparse(step.test))):
        raise Unsupported(function.name)
    inner.body.pop(index)
    return [*start, tables, last], condition(step.test, OTHER)


def yes_or_no(value, slot):
    if isinstance(value, ast.IfExp):
        return f"({yes_or_no(value.body, slot)} if {condition(value.test, {})} else {yes_or_no(value.orelse, slot)})"
    if ast.unparse(value) == "_bytes_eq(da, db, la)":
        return "bytes"
    return {"1": "True", "0": "False"}[ast.unparse(value)]


def two_words(root):
    """Whether 4 to 7 bytes are equal when the 4 at each end are."""
    for statement in functions_of(root, MEMORY)["pcc_memcmp"].body:
        if isinstance(statement, ast.If) and ast.unparse(statement.test) == "size >= 8" and len(statement.orelse) == 1:
            other = statement.orelse[0]
            return ast.unparse(other.test) == "size >= 4" and [ast.unparse(line) for line in other.body] == [TWO_WORDS] and not other.orelse
    return False


def nothing_follows(slot):
    raise Unsupported("the end of a function")


def translate(root=RUNTIME):
    here, strings = functions_of(root, SOURCE), functions_of(root, STRINGS)
    equal = outcome(statements(strings["py_str_eq"]), yes_or_no, {}, nothing_follows)
    there = outcome(statements(here["_dict_key_is_there"]), yes_or_no, {}, nothing_follows)
    rounds = outcome(statements(here["_dict_probe_rounds"]), result, {}, nothing_follows)
    look, other_key = looked_at(here["_dict_probe_fast0"])
    first = outcome(
        look, first_answer,
        {THERE: "key_is_there(kind, same, filled, tagged, text, long, empty, bytes)"}, nothing_follows,
    )
    return (
        HEADER
        + f'\n\ndef equal_texts({EQUAL}) -> Bool:\n    """``py_str_eq``."""\n    return {equal}\n'
        + f'\n\ndef key_is_there({KEY}) -> Bool:\n    """``_dict_key_is_there``."""\n    return {there}\n'
        + f'\n\ndef rounds({PARAMETERS}) -> And[Found, Where]:\n'
        + f'    """``_dict_probe_rounds``: a round, or that it goes on to the next."""\n    return {rounds}\n'
        + '\n\ndef other_key(ix: Int, used: Bool, hashed: Bool) -> Bool:\n    """Whether ``_dict_probe_fast0`` goes on from the first place."""\n'
        + f'    return {other_key}\n'
        + f'\n\ndef probe({PARAMETERS}, second: Bool, again: And[Bool, And[Found, Where]]) -> And[Bool, And[Found, Where]]:\n'
        + '    """``_dict_probe_fast0`` at one of the two places. ``again`` is what the rounds answer."""\n'
        + f'    return {first}\n'
        + '\n\ndef short_texts_are_two_words() -> Bool:\n    """``pcc_memcmp`` answers 0 for 4 to 7 bytes when the first four and the last four are equal."""\n'
        + f'    return {two_words(root)}\n'
    )


EQUAL = "same: Bool, filled: Bool, long: Bool, empty: Bool, bytes: Bool"
KEY = "kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool"
PARAMETERS = (
    "room: Bool, indices: Bool, entries: Bool, ix: Int, used: Bool, hashed: Bool,"
    " kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool,"
    " alike: Bool, unsure: Bool"
)
HEADER = '''"""How a dict looks for a key, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_dict_first``. Do not edit: change the
runtime and write it again. ``room``, ``indices`` and ``entries`` say that the
dict has its tables, ``ix`` is what the index has at the place of a round,
``used`` and ``hashed`` that this is an entry and has the hash of the key. The
entry's key is the ``same`` object, is ``filled`` (not NULL), ``tagged`` or a ``text``;
``long``, ``empty`` and ``bytes`` compare the two texts: equal length, length 0,
equal bytes. For a key of another type the dict's own comparison finds the two
``alike``, or is ``unsure``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Int, negsuc, nonneg


class Kind(Data):
    """What is looked for: ``kind`` 1, 2, 3 and 4."""


@dataclass(frozen=True)
class Number(Kind):
    """A tagged integer."""


@dataclass(frozen=True)
class Text(Kind):
    """A str."""


@dataclass(frozen=True)
class Name(Kind):
    """The bytes of a str that need not exist as an object."""


@dataclass(frozen=True)
class Other(Kind):
    """An object of another type, whose hash the caller has."""


class Found(Data):
    pass


@dataclass(frozen=True)
class Entry(Found):
    """The entry ``ix`` has the key."""


@dataclass(frozen=True)
class Missing(Found):
    pass


@dataclass(frozen=True)
class Ask(Found):
    """Only code of the program can compare the two keys."""


@dataclass(frozen=True)
class Later(Found):
    """What the next round answers."""


class Where(Data):
    """Where the key could be put, as ``insert_slot`` has it."""


@dataclass(frozen=True)
class Nowhere(Where):
    pass


@dataclass(frozen=True)
class First(Where):
    """At the place that is looked at."""


@dataclass(frozen=True)
class Tombstone(Where):
    pass


def number(kind: Kind) -> Bool:
    match kind:
        case Number():
            return True
        case _:
            return False


def name(kind: Kind) -> Bool:
    match kind:
        case Name():
            return True
        case _:
            return False


def string(kind: Kind) -> Bool:
    match kind:
        case Text():
            return True
        case _:
            return False


def other(kind: Kind) -> Bool:
    match kind:
        case Other():
            return True
        case _:
            return False


def placed(ix: Int) -> Bool:
    match ix:
        case nonneg(_):
            return True
        case negsuc(_):
            return False


def free(ix: Int) -> Bool:
    """-1."""
    match ix:
        case nonneg(_):
            return False
        case negsuc(_):
            return ~ix == 0


def removed(ix: Int) -> Bool:
    """-2."""
    match ix:
        case nonneg(_):
            return False
        case negsuc(_):
            return ~ix == 1
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
