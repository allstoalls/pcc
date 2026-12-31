"""Read how a comparison goes on where a class written in Python takes part.

``python -m pcc.proof.extract_declined_compare`` reads ``py_obj_richcompare``,
``_compare_after_methods``, ``_payloads_compare`` and ``_left_builtin_first``
of ``pcc/runtime/py/py_obj_ops_compare.py``, and ``_object_ne_comes_first`` and
what ``_binary_special_body`` answers of ``py_class_special.py``, and
``py_class_compare`` of ``py_class_operators.py``, and prints
``pcc/proof/declined_compare_source.py``. A test repeats this.

This translator is trusted. It checks that they are the ones below, word for
word. The dispatch asks the methods in their order, and a builtin type compares
with what ``_type_compares`` lists for it. ``_object_ne`` is the inverted answer
of ``__eq__``, and ``py_obj_eq_value`` for two operands without a builtin base
is what their ``__eq__`` methods and then identity answer. ``py_inherited_operands``
finds the two builtin values only where no class of the program has a method
for the comparison, and ``py_obj_eq_value`` and ``py_obj_lt`` ... of two such
values are the comparisons of their types, the first of them 0 where none has one.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

RUNTIME = Path(__file__).resolve().parents[1] / "runtime/py"
SOURCE = RUNTIME / "py_obj_ops_compare.py"
CHOICE = RUNTIME / "py_class_special.py"
VALUES = RUNTIME / "py_class_operators.py"
CHOSEN = """
exhausted: int = 0
if mode == 2 and load_i64(left_record, 0) != 0:
    exhausted = 2 if load_i64(right_record, 0) != 0 else 3
elif mode == 2 and load_i64(right_record, 0) != 0:
    exhausted = 4
store_i64(handled, 0, exhausted)
"""
AFTER = """
if chosen != 2:
    inherited: int = _payloads_compare(a, b, op, chosen)
    if inherited != _ORDER_UNSUPPORTED:
        return inherited
    if op == 3:
        plain_a: int = ptr_is_null(_order_payload(a))
        plain_b: int = ptr_is_null(_order_payload(b))
        if chosen == 0 and plain_a != 0 and (plain_b != 0):
            equal: int = py_obj_eq_value(a, b)
            return 1 if equal == 0 and py_err_occurred() == 0 else 0
        differs: int = -1
        if chosen != 3 and plain_a != 0:
            differs = _object_ne(a, b)
        if differs < 0 and chosen != 4 and (plain_b != 0):
            differs = _object_ne(b, a)
        if differs >= 0:
            return differs
if op == 2:
    return 1 if ptr_eq(a, b) != 0 else 0
if op == 3:
    return 1 if ptr_eq(a, b) == 0 else 0
_order_type_error(a, b, op)
return 0
"""
PAYLOADS = """
left = _order_payload(a)
right = _order_payload(b)
if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
    return _ORDER_UNSUPPORTED
if chosen == 3 and _type_compares(_type_of(right), _type_of(left), op) == 0:
    return _ORDER_UNSUPPORTED
if chosen == 4 and _type_compares(_type_of(left), _type_of(right), op) == 0:
    return _ORDER_UNSUPPORTED
if op == 2 or op == 3:
    equal: int = py_obj_eq_value(left, right)
    if py_err_occurred() != 0:
        return 0
    return equal if op == 2 else 1 - equal
verdict: int = _builtin_order(left, right, op)
return 0 if verdict == -1 else verdict
"""
LEFT = """
tag: int = _type_of(a)
if tag == PY_TYPE_COMPLEX and (op == 2 or op == 3):
    number = py_number_payload(b)
    if ptr_is_null(number) == 0:
        equal: int = _complex_numeric_equal(a, number, _type_of(number))
        return equal if op == 2 else 1 - equal
elif tag == PY_TYPE_SET:
    other = py_set_payload(b)
    if ptr_is_null(other) == 0:
        if (load_i32(a, PYOBJECTHEADER_FLAGS_OFFSET) ^ load_i32(other, PYOBJECTHEADER_FLAGS_OFFSET)) & PY_FLAG_SET_FROZEN != 0:
            return _payloads_compare(a, b, op, 0)
elif tag == PY_TYPE_BYTEARRAY or (tag == PY_TYPE_MEMORYVIEW and (op == 2 or op == 3)):
    data = py_bytes_payload(b)
    if ptr_is_null(data) != 0 and tag == PY_TYPE_MEMORYVIEW:
        data = py_bytearray_payload(b)
    if ptr_is_null(data) == 0:
        return _payloads_compare(a, b, op, 0)
return _ORDER_UNSUPPORTED
"""
WHOLE = """
answer: int = py_class_compare(a, b, op)
if answer == _ORDER_UNSUPPORTED:
    answer = _left_builtin_first(a, b, op)
asked: int = 0
if op == 3 and answer == _ORDER_UNSUPPORTED:
    asked = pcc_object_ne_comes_first(a, b)
    if asked > 0:
        differs: int = _object_ne(a, b)
        if differs >= 0:
            answer = differs
if answer == _ORDER_UNSUPPORTED and asked >= 0 and (py_err_occurred() == 0):
    selected = stack_alloc(8)
    store_i64(selected, 0, 0)
    result = py_user_richcompare_dispatch(a, b, op, selected)
    chosen: int = load_i64(selected, 0)
    if chosen == 1:
        return result
    if asked != 0:
        chosen = 2
    if py_err_occurred() == 0:
        answer = _compare_after_methods(a, b, op, chosen)
if py_err_occurred() != 0:
    return null()
return _owned_bool(answer)
"""
DIRECT = """
parts = stack_alloc(2 * C_POINTER_SIZE)
if py_inherited_operands(a, b, _comparison_name(op), _comparison_reflection(op), 0, parts) == 0:
    return _UNDECIDED
left = load_ptr(parts, 0)
right = load_ptr(parts, C_POINTER_SIZE)
left_kind: int = _kind(left)
right_kind: int = _kind(right)
if left_kind == 0 or right_kind == 0 or (ptr_eq(left, a) != 0 and ptr_eq(right, b) != 0):
    return _UNDECIDED
if op != 2 and op != 3 and (left_kind | right_kind >= _COMPLEX):
    if left_kind != right_kind or left_kind == _COMPLEX or left_kind > _SET:
        return _UNDECIDED
items: int = 1 if left_kind | right_kind >= _LIST else 0
if items != 0:
    py_incref(a)
    py_incref(b)
if op == 2 or op == 3:
    answer: int = py_obj_eq_value(left, right)
    if op == 3 and py_err_occurred() == 0:
        answer = 1 - answer
elif op == 0:
    answer = py_obj_lt(left, right)
elif op == 1:
    answer = py_obj_le(left, right)
elif op == 4:
    answer = py_obj_gt(left, right)
else:
    answer = py_obj_ge(left, right)
if items != 0:
    py_decref(b)
    py_decref(a)
return answer
"""
TURN = """
left = _comparison_class(a)
right = _comparison_class(b)
if ptr_is_null(left) != 0 or ptr_is_null(right) != 0 or ptr_eq(left, right) != 0:
    return 0
entry = _class_special_selection(left, _comparison_special(3))
if ptr_is_null(entry) != 0 or load_i32(entry, 12) != _SELECTS_NOTHING:
    return 0
entry = _class_special_selection(right, _comparison_special(3))
if ptr_is_null(entry) != 0 or load_i32(entry, 12) == _SELECTS_NOTHING:
    return 0
derived: int = py_obj_issubclass(right, left)
if derived < 0 or py_err_occurred() != 0:
    return -1
return 1 if derived == 0 else 0
"""


class Unsupported(ValueError):
    pass


def _said(text: str) -> list[str]:
    return [ast.unparse(node) for node in ast.parse(text).body]


def _body(tree: ast.Module, name: str) -> list[str]:
    function, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    return [ast.unparse(node) for node in function.body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]


def translate(source: str | None = None, choice: str | None = None, values: str | None = None) -> str:
    source = SOURCE.read_text(encoding="utf-8") if source is None else source
    choice = CHOICE.read_text(encoding="utf-8") if choice is None else choice
    values = VALUES.read_text(encoding="utf-8") if values is None else values
    compares, chooses = ast.parse(source), ast.parse(choice)
    for tree, name, text in (
        (compares, "_compare_after_methods", AFTER), (compares, "_payloads_compare", PAYLOADS), (compares, "_left_builtin_first", LEFT),
        (chooses, "_object_ne_comes_first", TURN), (ast.parse(values), "py_class_compare", DIRECT),
    ):
        if _body(tree, name) != _said(text):
            raise Unsupported(name)
    whole, = [node for node in compares.body if isinstance(node, ast.FunctionDef) and node.name == "py_obj_richcompare"]
    methods, = [node for node in ast.walk(whole) if isinstance(node, ast.If) and "_class_has_methods" in ast.unparse(node.test)]
    if [ast.unparse(node) for node in methods.body] != _said(WHOLE):
        raise Unsupported("py_obj_richcompare")
    body, = [node for node in chooses.body if isinstance(node, ast.FunctionDef) and node.name == "_binary_special_body"]
    last = body.body[-2]
    if not isinstance(last, ast.If) or ast.unparse(last.test) != "ptr_is_null(handled) == 0" or [ast.unparse(node) for node in last.body] != _said(CHOSEN):
        raise Unsupported("_binary_special_body")
    return TEXT


TEXT = '''"""How a comparison goes on where a class written in Python takes part, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_declined_compare``. Do not edit:
change the runtime and write it again. An answer is ``Nothing`` where the
comparison asked returns NotImplemented. ``right_first`` says that the class of
the right operand derives from that of the left one, ``same`` that both are one
object, and ``direct`` that no class of the program has a method for it: each
operand is a value of a builtin type or an instance that keeps one.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Just, Maybe, Nothing
from pcc.proof.runtime import Bool, Data, Nat


class Side(Data):
    """What compares for an operand: the first of these that its class has."""


@dataclass(frozen=True)
class Method(Side):
    """A method that the dispatch knows, with its answer, and that of a
    builtin type further down, which is not asked."""

    said: Maybe[Bool]
    base: Maybe[Bool]


@dataclass(frozen=True)
class Builtin(Side):
    """The comparison of a builtin type that the dispatch does not know."""

    held: Maybe[Bool]


@dataclass(frozen=True)
class Plain(Side):
    """That of ``object``, with the answer of the ``__eq__`` of the class."""

    eq: Maybe[Bool]


class Operator(Data):
    pass


@dataclass(frozen=True)
class Equal(Operator):
    pass


@dataclass(frozen=True)
class Differs(Operator):
    pass


@dataclass(frozen=True)
class Order(Operator):
    pass


class Answer(Data):
    pass


@dataclass(frozen=True)
class Truth(Answer):
    value: Bool


@dataclass(frozen=True)
class NotSupported(Answer):
    """TypeError."""


def said_by(side: Side) -> Maybe[Bool]:
    match side:
        case Method(said, _):
            return said
        case Builtin(_):
            return Nothing()
        case Plain(_):
            return Nothing()


def held_by(side: Side) -> Maybe[Bool]:
    """``_payloads_compare`` with the type of this operand."""
    match side:
        case Method(_, base):
            return base
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def at_once(side: Side) -> Maybe[Bool]:
    """``_left_builtin_first``."""
    match side:
        case Method(_, _):
            return Nothing()
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def type_says(side: Side) -> Maybe[Bool]:
    """The comparison of the builtin type, where the class has no other."""
    match side:
        case Method(said, _):
            return said
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def eq_of(side: Side) -> Maybe[Bool]:
    match side:
        case Method(_, _):
            return Nothing()
        case Builtin(_):
            return Nothing()
        case Plain(eq):
            return eq


def selects(side: Side) -> Bool:
    match side:
        case Method(_, _):
            return True
        case Builtin(_):
            return False
        case Plain(_):
            return False


def plain(side: Side) -> Bool:
    match side:
        case Method(_, _):
            return False
        case Builtin(_):
            return False
        case Plain(_):
            return True


def chosen(a: Side, b: Side) -> Nat:
    """``_binary_special_body`` when no method answered."""
    if selects(a):
        return 2 if selects(b) else 3
    return 4 if selects(b) else 0


def first_of(one: Maybe[Bool], other: Maybe[Bool]) -> Maybe[Bool]:
    match one:
        case Just(value):
            return Just(value)
        case Nothing():
            return other


def equals(right_first: Bool, first: Maybe[Bool], second: Maybe[Bool], same: Bool) -> Bool:
    """``py_obj_eq_value``: the methods in their order, then identity."""
    match (first_of(second, first) if right_first else first_of(first, second)):
        case Just(value):
            return value
        case Nothing():
            return same


def by_identity(op: Operator, same: Bool) -> Answer:
    match op:
        case Equal():
            return Truth(same)
        case Differs():
            return Truth(not same)
        case Order():
            return NotSupported()


def inverted(asked: Bool, answer: Maybe[Bool], other: Answer) -> Answer:
    if not asked:
        return other
    match answer:
        case Just(value):
            return Truth(not value)
        case Nothing():
            return other


def after(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, number: Nat) -> Answer:
    """``_compare_after_methods``."""
    if number == 2:
        return by_identity(op, same)
    match (held_by(b) if number == 3 else (held_by(a) if number == 4 else first_of(held_by(a), held_by(b)))):
        case Just(value):
            return Truth(value)
        case Nothing():
            match op:
                case Equal():
                    return by_identity(op, same)
                case Differs():
                    if number == 0 and (plain(a) and plain(b)):
                        return Truth(not equals(right_first, eq_of(a), eq_of(b), same))
                    return inverted(not (number == 3) and plain(a), eq_of(a),
                                    inverted(not (number == 4) and plain(b), eq_of(b), by_identity(op, same)))
                case Order():
                    return by_identity(op, same)


def dispatched(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, asked: Bool) -> Answer:
    """``py_user_richcompare_dispatch``, then what remains."""
    match (first_of(said_by(b), said_by(a)) if right_first else first_of(said_by(a), said_by(b))):
        case Just(value):
            return Truth(value)
        case Nothing():
            return after(a, b, op, right_first, same, 2 if asked else chosen(a, b))


def by_methods(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool) -> Answer:
    """``py_obj_richcompare`` where ``py_class_compare`` does not decide."""
    match (Nothing() if right_first else at_once(a)):
        case Just(value):
            return Truth(value)
        case Nothing():
            match op:
                case Equal():
                    return dispatched(a, b, op, right_first, same, False)
                case Differs():
                    if plain(a) and (selects(b) and not right_first):
                        match eq_of(a):
                            case Just(value):
                                return Truth(not value)
                            case Nothing():
                                return dispatched(a, b, op, right_first, same, True)
                    return dispatched(a, b, op, right_first, same, False)
                case Order():
                    return dispatched(a, b, op, right_first, same, False)


def compared(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool) -> Answer:
    """``py_obj_richcompare``, which begins with ``py_class_compare``."""
    if not direct:
        return by_methods(a, b, op, right_first, same)
    match first_of(type_says(a), type_says(b)):
        case Just(value):
            return Truth(value)
        case Nothing():
            match op:
                case Equal():
                    return Truth(False)
                case Differs():
                    return Truth(True)
                case Order():
                    return by_methods(a, b, op, right_first, same)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
