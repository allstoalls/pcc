"""Read how a call with ``*`` and ``**`` operands reaches its values, and when each operand is unpacked.

``python -m pcc.proof.extract_unpacked_call`` reads ``_unpacked_flat`` and
``_unpacked_release`` of ``py_call_splat_runtime.py`` and the rule of
``_emit_slot_call_unpacked`` in ``call_object_lowering.py``, and prints
``pcc/proof/unpacked_call_source.py``. A test repeats this.

This translator is trusted. Which word a copied value gets, how far the count of
owners then goes, what gets an owner and gives it back, how many words there are
and the condition under which an operand is unpacked at once stand in the model.
A digest covers everything else in these functions and the other ways of the
entry. After a change there, compare it with the model and run this module with
``--locks``.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys

PCC = Path(__file__).resolve().parents[1]
RUNTIME = PCC / "runtime/py/py_call_splat_runtime.py"
COMPILER = PCC / "frontends/python/codegen/call_object_lowering.py"

FUNCTIONS = (
    "_unpacked_items", "_unpacked_mapping", "py_call_hold_star", "_unpacked_publish", "py_obj_call_unpacked_roots", "_unpacked_makes_dict",
    "_unpacked_with_class", "_unpacked_release", "_unpacked_is_named", "_unpacked_flat", "_unpacked_vector", "_unpacked_built",
    "_unpacked_build_args", "_unpacked_build_keywords",
)
#: The parts of ``hold`` and what the model calls them.
CONDITION = {
    "star": "star",
    "len(positional) > 1": "several",
    "not isinstance(operand, (StrLit, BytesLit))": "bnot(constant)",
    "not all((_operand_is_quiet(self, value) for value in later))": "bnot(quiet)",
}
#: What the compiler does with it, and how it treats keywords.
COMPILED = (
    "later = tuple(operands[index + 1:])",
    "star = not named and operand is not positional[index]",
    """
if named and merges:
    break
""",
    """
if hold:
    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
    self._cpy_operand_cleanup_block = self._try_err_block
    self._emit_hold_star(source, operand.span, label)
""",
    """
if star:
    stars |= 1 << index
""",
    """
for index, (name, _) in enumerate(keywords):
    if name == '**' and (not all((_operand_is_quiet(self, value) for _, value in keywords[index + 1:]))):
        merges = True
""",
)


class Unsupported(ValueError):
    pass


def require(ok, what):
    if not ok:
        raise Unsupported("unpacked call: " + what)


def without_docstring(node):
    if ast.get_docstring(node) is not None:
        node.body = node.body[1:]
    return node


def digest(node):
    return hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()


def step_of(node, name):
    """What ``name = name + step`` adds, which the digest then leaves out."""
    require(isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name and isinstance(node.value, ast.BinOp)
            and isinstance(node.value.op, ast.Add) and ast.unparse(node.value.left) == name, "step of " + name)
    step = ast.unparse(node.value.right)
    node.value.right = ast.Constant(0)
    return step


def assigned(body, name):
    """The last statement of a block that gives ``name`` a value."""
    found = [node for node in body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name]
    require(bool(found), name)
    return found[-1]


def one(function, test, kind=ast.If):
    found = [node for node in ast.walk(function) if isinstance(node, kind) and ast.unparse(node.test) == test]
    require(len(found) == 1, test)
    return found[0]


def place_of(body, value):
    """The word of ``first`` that gets ``value``."""
    found = [node.value for node in body if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
             and ast.unparse(node.value.func) == "store_ptr" and ast.unparse(node.value.args[0]) == "first"
             and ast.unparse(node.value.args[2]) == value]
    require(len(found) == 1, "word of " + value)
    words = {"0": 0, "C_POINTER_SIZE": 1}
    place = ast.unparse(found[0].args[1])
    require(place in words, "word of " + value)
    found[0].args[1] = ast.Constant(0)
    return words[place]


def flat(function):
    lists = one(function, "given + size <= _UNPACKED_VALUES").body
    copied = [node for node in lists if isinstance(node, ast.While)]
    require(len(copied) == 1, "copy of a list")
    sizes = {"size": "length(values)"}
    step = step_of(assigned(lists, "owners"), "owners")
    terms = {
        "list_step": sizes.get(step, step),
        "copy_step": step_of(assigned(copied[0].body, "taken"), "taken"),
    }
    entry = None
    for node in ast.walk(function):
        if isinstance(node, ast.While) and ast.unparse(node.test) == "left > 0":
            entry = [item for item in node.body if isinstance(item, ast.If)][0].body
    require(entry is not None, "items of a dict")
    value, name = place_of(entry, "load_ptr(entry, DICTENTRY_VALUE_OFFSET)"), place_of(entry, "name")
    require(value != name, "words of an item")
    terms["value_at"] = str(value)
    terms["kept"] = "value, name" if value < name else "name, value"
    terms["entry_step"] = step_of(assigned(entry, "owners"), "owners")
    terms["count_step"] = step_of(assigned(one(function, "index < owners", ast.While).body, "index"), "index")
    return terms


def release(function):
    loop = one(function, "count > 0", ast.While)
    call = loop.body[-1].value if isinstance(loop.body[-1], ast.Expr) else None
    require(isinstance(call, ast.Call) and ast.unparse(call.func) == "pcc_gc_store_root", "release")
    address = call.args[0]
    require(isinstance(address, ast.Call) and isinstance(address.args[1], ast.BinOp), "released word")
    words = {"count": "count - 1", "count - 1": "(count - 1) - 1", "count + 1": "count"}
    word = ast.unparse(address.args[1].left)
    require(word in words, "released word")
    address.args[1].left = ast.Constant(0)
    return words[word]


def number(body, name):
    for node in body:
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == name and isinstance(node.value, ast.Constant):
            return node.value.value
    raise Unsupported("unpacked call: " + name)


def compiled(text):
    body = ast.parse(text).body
    quiet = [node for node in body if isinstance(node, ast.FunctionDef) and node.name == "_operand_is_quiet"]
    emits = [node for item in body if isinstance(item, ast.ClassDef) for node in item.body
             if isinstance(node, ast.FunctionDef) and node.name == "_emit_slot_call_unpacked"]
    require(len(quiet) == 1 and len(emits) == 1, "lowering")
    statements = [ast.unparse(node) for node in ast.walk(emits[0]) if isinstance(node, ast.stmt)]
    for wanted in COMPILED:
        require(statements.count(ast.unparse(ast.parse(wanted).body[0])) == 1, wanted.strip())
    rule = [node.value for node in ast.walk(emits[0]) if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "hold"]
    require(len(rule) == 1 and isinstance(rule[0], ast.BoolOp) and isinstance(rule[0].op, ast.And), "hold")
    parts = [ast.unparse(part) for part in rule[0].values]
    require(all(part in CONDITION for part in parts), "hold")
    made = CONDITION[parts[-1]]
    for part in reversed(parts[:-1]):
        made = f"band({CONDITION[part]}, {made})"
    return made, digest(without_docstring(quiet[0]))


def project(runtime=None, compiler=None):
    body = ast.parse(RUNTIME.read_text("utf-8") if runtime is None else runtime).body
    functions = {node.name: without_docstring(node) for node in body if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS}
    require(len(functions) == len(FUNCTIONS), "functions")
    terms = flat(functions["_unpacked_flat"])
    terms["given_back"] = release(functions["_unpacked_release"])
    terms["values"], terms["held"] = number(body, "_UNPACKED_VALUES"), number(body, "_UNPACKED_HELD")
    words = number(body, "_UNPACKED_HELD_WORDS")
    require(words == terms["held"] + 1, "frame")
    require(any(ast.unparse(node) == f"define_global_i32('pcc_unpacked_held_map', {words})" for node in body), "frame map")
    terms["made"], quiet = compiled(COMPILER.read_text("utf-8") if compiler is None else compiler)
    locks = {name: digest(functions[name]) for name in FUNCTIONS}
    locks["_operand_is_quiet"] = quiet
    return terms, locks


LOCKS = {
    "_unpacked_items": "486db188866e971ae05ad06e26d43e6164ed49cab81daff5a3a4d2128fa05317",
    "_unpacked_mapping": "72ca690660947175dbd75f3eac069188deed034d6835818c51a87be010812bbd",
    "py_call_hold_star": "ba3fe89843c170310954b5de479442eb0f519c4b52b4fb32fa533f2bf9f50a45",
    "_unpacked_publish": "3a8001a67533a4a3b765268a751d37173a127e3345ad5644be7b5ecb71da6000",
    "py_obj_call_unpacked_roots": "e9a16642192953f077022be2fe70e467ee4503121c4e90e640dfa12b9e35500e",
    "_unpacked_makes_dict": "6f75d9fb311a8f4da24a53b581e5e277a64eda029852d9dacacf2dd9f0f2c275",
    "_unpacked_with_class": "6474f70f6f79e2eeddec863c65315039ab4a5746de43444d55b2a9d10ae00efe",
    "_unpacked_release": "02de8eb9a0f9b052cf98dba296f83dc0a202f5954b0063bb0a4297cd8b0688d4",
    "_unpacked_is_named": "d5d44299d2164802415cc80f772a9eeb88d4b82121d8d6f9f98694d6c9548756",
    "_unpacked_flat": "9bf2426deeafc2ce0dc70890a9ae8a86c19bfaa784ab3831a1dd7da7b0067d44",
    "_unpacked_vector": "a7bbf8da0fd13e399da4f3a02a15f8c4644d489490778c1c6ace0973a0379d16",
    "_unpacked_built": "5efe577f052518c4a9e672c0b57f09b717c44def3966fdb5c376e047ef5d254b",
    "_unpacked_build_args": "81b99a405d8035956d03875ddf397ff287cbc26f4ebcf781d83a4211833e7057",
    "_unpacked_build_keywords": "f93ebdac6d0836bb9afcb7651598ba136051f0527d260625d75ec1ccc7fbbe13",
    "_operand_is_quiet": "c5384424c8f1f7f870b3380ee0554e94aac6c7f11fc576ea5b6d79edede21372",
}


def translate(runtime=None, compiler=None):
    terms, locks = project(runtime, compiler)
    changed = [name for name in locks if locks[name] != LOCKS.get(name)]
    require(not changed, "another " + ", ".join(changed))
    return MODEL.format(**terms)


MODEL = '''"""What a call with unpacked operands points at and keeps, translated from the sources of the runtime and the compiler.

Written by ``python -m pcc.proof.extract_unpacked_call``. Do not edit: change
the source and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append, length, mapped
from pcc.proof.prelude import Data, band, bnot
from pcc.proof.runtime import Bool, Nat


class Operand(Data):
    """A positional operand and the values that it gives."""


@dataclass(frozen=True)
class Single(Operand):
    value: Nat


@dataclass(frozen=True)
class Fixed(Operand):
    """``*x`` of a tuple, whose items are slots themselves."""
    values: list[Nat]


@dataclass(frozen=True)
class Changing(Operand):
    """``*x`` of a list, which another call can change: its items are copied."""
    values: list[Nat]


class Entry(Data):
    pass


@dataclass(frozen=True)
class Item(Entry):
    name: Nat
    value: Nat


class Keyword(Data):
    """A keyword operand."""


@dataclass(frozen=True)
class Named(Keyword):
    name: Nat
    value: Nat


@dataclass(frozen=True)
class Mapping(Keyword):
    """``**m`` of a dict, which is copied too."""
    entries: list[Entry]


class Place(Data):
    """The slot that a word of the call points at."""


@dataclass(frozen=True)
class There(Place):
    """One that the caller or the tuple keeps, and its value."""
    value: Nat


@dataclass(frozen=True)
class Here(Place):
    """A word of ``held``."""
    index: Nat


def copies(first: Nat, values: list[Nat]) -> list[Place]:
    match values:
        case []:
            return []
        case [_, *rest]:
            return [Here(first), *copies(first + {copy_step}, rest)]


def positional(operands: list[Operand], owners: Nat) -> list[Place]:
    """Where the positional values stand, with ``owners`` words of ``held`` in use."""
    match operands:
        case []:
            return []
        case [Single(value), *rest]:
            return [There(value), *positional(rest, owners)]
        case [Fixed(values), *rest]:
            return append(mapped(values, There), positional(rest, owners))
        case [Changing(values), *rest]:
            return append(copies(owners, values), positional(rest, owners + {list_step}))


def positional_held(operands: list[Operand]) -> list[Nat]:
    """What these operands put into ``held``."""
    match operands:
        case []:
            return []
        case [Changing(values), *rest]:
            return append(values, positional_held(rest))
        case [_, *rest]:
            return positional_held(rest)


def entry_places(entries: list[Entry], owners: Nat) -> list[Place]:
    match entries:
        case []:
            return []
        case [_, *rest]:
            return [Here(owners + {value_at}), *entry_places(rest, owners + {entry_step})]


def entry_held(entries: list[Entry]) -> list[Nat]:
    """The name has an owner too, for the callee can clear the dict."""
    match entries:
        case []:
            return []
        case [Item(name, value), *rest]:
            return [{kept}, *entry_held(rest)]


def keyword(operands: list[Keyword], owners: Nat) -> list[Place]:
    """Where the values of the keywords stand."""
    match operands:
        case []:
            return []
        case [Named(_, value), *rest]:
            return [There(value), *keyword(rest, owners)]
        case [Mapping(entries), *rest]:
            return append(entry_places(entries, owners), keyword(rest, owners + length(entry_held(entries))))


def keyword_held(operands: list[Keyword]) -> list[Nat]:
    match operands:
        case []:
            return []
        case [Mapping(entries), *rest]:
            return append(entry_held(entries), keyword_held(rest))
        case [_, *rest]:
            return keyword_held(rest)


def counted(index: Nat, words: Nat) -> list[Nat]:
    """The words of ``held`` that get an owner, ``words`` of them from ``index`` on."""
    match words:
        case 0:
            return []
        case _:
            return [index, *counted(index + {count_step}, words - 1)]


def released(count: Nat) -> list[Nat]:
    """The words whose owners ``_unpacked_release`` gives back, one after the other."""
    match count:
        case 0:
            return []
        case _:
            return [{given_back}, *released(count - 1)]


def values_at_most() -> Nat:
    return {values}


def words_held() -> Nat:
    return {held}


def made_in_place(star: Bool, several: Bool, constant: Bool, quiet: Bool) -> Bool:
    """Whether the compiler makes ``*x`` a tuple before it evaluates the next
    operand. ``quiet``: evaluating those that follow runs nothing."""
    return {made}
'''


if __name__ == "__main__":
    if sys.argv[1:] == ["--locks"]:
        for name, value in project()[1].items():
            print(f"    \"{name}\": \"{value}\",")
    else:
        sys.stdout.write(translate())
