"""Read how a comparison goes on where a class written in Python takes part.

``python -m pcc.proof.extract_declined_compare`` reads ``py_obj_richcompare``,
``_compare_declined``, ``_compare_after_methods``, ``_payloads_compare`` and
``_left_builtin_first`` of ``pcc/runtime/py/py_obj_ops_compare.py``, and
``py_instances_compare_function`` with its helpers, ``_object_ne_comes_first``
and what ``_binary_special_body`` answers of ``py_class_special.py``, and prints
``pcc/proof/declined_compare_source.py``. A test repeats this.

This translator is trusted. It checks that they are the ones below, word for
word. The dispatch asks the methods in their order, and a builtin type compares
with what ``_type_compares`` lists for it. ``_object_ne`` is the inverted answer
of ``__eq__``, and ``py_obj_eq_value`` for two operands without a builtin base
is what their ``__eq__`` methods and then identity answer. The record of a class
says which method it selects and, in its fifth word, whether the rest of its
behaviour is that of ``object`` (1) or the comparison that of a builtin base.
``_eq_vector_call`` and ``_compare_reflected_call`` return what the method does,
and ``py_obj_eq_value`` and ``_builtin_order`` of two builtin values are the
comparisons of their types, the first of them 0 where none has one.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

RUNTIME = Path(__file__).resolve().parents[1] / "runtime/py"
SOURCE = RUNTIME / "py_obj_ops_compare.py"
CHOICE = RUNTIME / "py_class_special.py"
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
answer: int = _left_builtin_first(a, b, op)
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
SIDE = """
if is_tagged_int(value) != 0:
    return _COMPARES_AS_VALUE
tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag <= PY_TYPE_SET or tag == PY_TYPE_COMPLEX or tag == PY_TYPE_BYTES:
    return _COMPARES_AS_VALUE
if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE) or tag == PY_TYPE_VALUEBOX:
    return 0
cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
entry = _special_record(cls, _comparison_special(op))
if ptr_is_null(entry) != 0:
    if not _ptr_is_instance(value):
        return 0
    entry = _class_special_selection(cls, _comparison_special(op))
    if ptr_is_null(entry) != 0:
        return 0
behind: int = load_i64(entry, 32)
if behind == _BUILTIN_PART:
    return _COMPARES_AS_PART
if load_i32(entry, 12) == _SELECTS_NOTHING:
    return _COMPARES_AS_OBJECT if behind == 1 else 0
if load_i32(entry, 12) != _SELECTS_FUNCTION:
    return 0
function = _attr_res_hold(entry)
if ptr_is_null(function) != 0:
    return 0
store_ptr(function_out, 0, function)
return _COMPARES_BY_FUNCTION + _COMPARES_AS_OBJECT if behind == 1 else _COMPARES_BY_FUNCTION
"""
ONE_CLASS = """
if is_tagged_int(b) != 0 or load_i32(a, PYOBJECTHEADER_TYPE_TAG_OFFSET) != load_i32(b, PYOBJECTHEADER_TYPE_TAG_OFFSET):
    return 0
return ptr_eq(pcc_gc_load_ptr(a, ptr_add(a, PYINSTANCEOBJECT_CLS_OFFSET)), pcc_gc_load_ptr(b, ptr_add(b, PYINSTANCEOBJECT_CLS_OFFSET)))
"""
CALLS = """
if ptr_is_null(first) == 0:
    result = _eq_vector_call(first, a, b, handled)
    if load_i64(handled, 0) == 0 or ptr_is_null(result) != 0:
        return result
    if ptr_eq(result, global_load_ptr('py_NotImplemented')) == 0:
        return result
    py_decref(result)
if ptr_is_null(second) == 0:
    store_i64(handled, 0, 1)
    result = _compare_reflected_call(second, b, a)
    if ptr_is_null(result) != 0 or ptr_eq(result, global_load_ptr('py_NotImplemented')) == 0:
        return result
    py_decref(result)
answer: int = 2
if ptr_is_null(second) != 0:
    answer = 3 + swapped
elif ptr_is_null(first) != 0:
    answer = 4 - swapped
store_i64(handled, 0, answer)
return null()
"""
FUNCTIONS = """
store_i64(handled, 0, 0)
if py_err_occurred() != 0:
    return null()
functions = stack_alloc(2 * C_POINTER_SIZE)
store_ptr(functions, 0, null())
store_ptr(functions, C_POINTER_SIZE, null())
left: int = _comparison_side(a, op, functions)
if left == 0:
    return null()
first = load_ptr(functions, 0)
second = null()
right: int = 0
one_class: int = 0 if left == _COMPARES_AS_VALUE else _instances_of_one_class(a, b)
if one_class != 0 and (op == 2 or op == 3):
    right = left
    if ptr_is_null(first) == 0:
        second = first
        py_incref(second)
else:
    right = _comparison_side(b, op if op == 2 or op == 3 else 6 - op if op == 1 or op == 5 else 4 - op, ptr_add(functions, C_POINTER_SIZE))
    second = load_ptr(functions, C_POINTER_SIZE)
if left & right & _COMPARES_AS_VALUE != 0:
    store_i64(handled, 0, 5)
    return null()
known: int = 1
swapped: int = 0
if left & _COMPARES_AS_VALUE != 0:
    known = 0 if op == 3 and left == _COMPARES_AS_PART else right & _COMPARES_AS_OBJECT
elif right == 0:
    known = 0
elif op == 3 and ptr_is_null(first) != 0 and (right != _COMPARES_AS_VALUE) and (left + right != 2 * _COMPARES_AS_OBJECT):
    known = 0
elif one_class == 0 and right != _COMPARES_AS_VALUE and (right != _COMPARES_AS_OBJECT):
    swapped = _instance_class_derives(b, a)
    if right == _COMPARES_AS_PART and swapped != 0:
        known = 0
if known != 0 and ptr_is_null(first) != 0 and (ptr_is_null(second) != 0):
    if op == 3:
        return _object_differs(a, b, handled)
    store_i64(handled, 0, 2)
    return null()
result = null()
if known != 0:
    py_incref(a)
    py_incref(b)
    if swapped != 0:
        result = _compare_by_functions(b, a, second, first, 1, handled)
    else:
        result = _compare_by_functions(a, b, first, second, 0, handled)
    py_decref(b)
    py_decref(a)
    if load_i64(handled, 0) >= 3 and (left | right) & _COMPARES_AS_OBJECT + _COMPARES_AS_VALUE == _COMPARES_AS_OBJECT + _COMPARES_AS_VALUE:
        store_i64(handled, 0, 2)
if ptr_is_null(second) == 0:
    py_decref(second)
if ptr_is_null(first) == 0:
    py_decref(first)
return result
"""
OBJECT_DIFFERS = """
result = py_instances_compare_function(a, b, 2, handled)
if ptr_is_null(result) != 0:
    return null()
truth: int = py_obj_truthy(result)
py_decref(result)
if py_err_occurred() != 0:
    return null()
return py_bool_from_bit(1 if truth == 0 else 0)
"""
DECLINED = """
if chosen != 5:
    return _compare_after_methods(a, b, op, chosen)
py_incref(a)
py_incref(b)
answer: int = _compare_after_methods(a, b, op, 0)
py_decref(b)
py_decref(a)
return answer
"""
FIRST = """
at_once = stack_alloc(8)
direct = py_instances_compare_function(a, b, op, at_once)
left_over: int = load_i64(at_once, 0)
if left_over == 1:
    return direct
if left_over != 0:
    verdict: int = _compare_declined(a, b, op, left_over)
    return null() if py_err_occurred() != 0 else _owned_bool(verdict)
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


def translate(source: str | None = None, choice: str | None = None) -> str:
    source = SOURCE.read_text(encoding="utf-8") if source is None else source
    choice = CHOICE.read_text(encoding="utf-8") if choice is None else choice
    compares, chooses = ast.parse(source), ast.parse(choice)
    for tree, name, text in (
        (compares, "_compare_after_methods", AFTER), (compares, "_payloads_compare", PAYLOADS), (compares, "_left_builtin_first", LEFT),
        (compares, "_compare_declined", DECLINED), (chooses, "_object_ne_comes_first", TURN), (chooses, "_comparison_side", SIDE),
        (chooses, "_instances_of_one_class", ONE_CLASS), (chooses, "_compare_by_functions", CALLS),
        (chooses, "py_instances_compare_function", FUNCTIONS), (chooses, "_object_differs", OBJECT_DIFFERS),
    ):
        if _body(tree, name) != _said(text):
            raise Unsupported(name)
    whole, = [node for node in compares.body if isinstance(node, ast.FunctionDef) and node.name == "py_obj_richcompare"]
    methods, = [node for node in ast.walk(whole) if isinstance(node, ast.If) and "_class_has_methods" in ast.unparse(node.test)]
    at_first, = [node for node in ast.walk(whole) if isinstance(node, ast.If) and "_one_is_instance" in ast.unparse(node.test)]
    if [ast.unparse(node) for node in methods.body] != _said(WHOLE) or [ast.unparse(node) for node in at_first.body] != _said(FIRST):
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
object, and ``direct`` that ``py_instances_compare_function`` knows what
compares for each operand.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Just, Maybe, Nothing
from pcc.proof.runtime import Bool, Data, Nat


class Base(Data):
    """What the class of a method has for the comparison behind it."""


@dataclass(frozen=True)
class ObjectOnly(Base):
    """What ``object`` has: ``_COMPARES_AS_OBJECT``."""


@dataclass(frozen=True)
class Inherits(Base):
    """Something else, which is not asked, with its answer."""

    held: Maybe[Bool]


class Side(Data):
    """What compares for an operand: the first of these that its class has."""


@dataclass(frozen=True)
class Method(Side):
    """A method of the program, with its answer."""

    said: Maybe[Bool]
    base: Base


@dataclass(frozen=True)
class Kept(Side):
    """The comparison of the builtin base of an instance, which the dispatch
    knows as a method of its class: ``_COMPARES_AS_PART``."""

    held: Maybe[Bool]


@dataclass(frozen=True)
class Builtin(Side):
    """The comparison of a builtin type that the dispatch does not know, which
    is that of a value of this type."""

    held: Maybe[Bool]


@dataclass(frozen=True)
class Plain(Side):
    """That of ``object``, with the answer of the ``__eq__`` of the class if
    it has one."""

    eq: Maybe[Maybe[Bool]]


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
        case Kept(held):
            return held
        case Builtin(_):
            return Nothing()
        case Plain(_):
            return Nothing()


def behind(base: Base) -> Maybe[Bool]:
    match base:
        case ObjectOnly():
            return Nothing()
        case Inherits(held):
            return held


def held_by(side: Side) -> Maybe[Bool]:
    """``_payloads_compare`` with the type of this operand."""
    match side:
        case Method(_, base):
            return behind(base)
        case Kept(held):
            return held
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def at_once(side: Side) -> Maybe[Bool]:
    """``_left_builtin_first``."""
    match side:
        case Method(_, _):
            return Nothing()
        case Kept(_):
            return Nothing()
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def answer_of(eq: Maybe[Maybe[Bool]]) -> Maybe[Bool]:
    match eq:
        case Just(answer):
            return answer
        case Nothing():
            return Nothing()


def eq_of(side: Side) -> Maybe[Bool]:
    match side:
        case Method(_, _):
            return Nothing()
        case Kept(_):
            return Nothing()
        case Builtin(_):
            return Nothing()
        case Plain(eq):
            return answer_of(eq)


def selects(side: Side) -> Bool:
    """Whether the dispatch finds a method."""
    match side:
        case Method(_, _):
            return True
        case Kept(_):
            return True
        case Builtin(_):
            return False
        case Plain(_):
            return False


def plain(side: Side) -> Bool:
    match side:
        case Method(_, _):
            return False
        case Kept(_):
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
    """``py_obj_richcompare`` where ``py_instances_compare_function`` leaves all to it."""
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


class Found(Data):
    """What ``py_instances_compare_function`` leaves."""


@dataclass(frozen=True)
class General(Found):
    """Nothing was called, and the rest of ``py_obj_richcompare`` decides."""


@dataclass(frozen=True)
class Decided(Found):
    value: Bool


@dataclass(frozen=True)
class Left(Found):
    """Nobody decided, with the number in ``handled``."""

    number: Nat


def only_object(base: Base) -> Bool:
    match base:
        case ObjectOnly():
            return True
        case Inherits(_):
            return False


def as_object(side: Side) -> Bool:
    """``_COMPARES_AS_OBJECT``."""
    match side:
        case Method(_, base):
            return only_object(base)
        case Kept(_):
            return False
        case Builtin(_):
            return False
        case Plain(_):
            return True


def by_function(side: Side) -> Bool:
    """``_COMPARES_BY_FUNCTION``."""
    match side:
        case Method(_, _):
            return True
        case Kept(_):
            return False
        case Builtin(_):
            return False
        case Plain(_):
            return False


def function_says(side: Side) -> Maybe[Bool]:
    match side:
        case Method(said, _):
            return said
        case Kept(_):
            return Nothing()
        case Builtin(_):
            return Nothing()
        case Plain(_):
            return Nothing()


def as_value(side: Side) -> Bool:
    """``_COMPARES_AS_VALUE``, a part of ``_COMPARES_AS_PART``."""
    match side:
        case Method(_, _):
            return False
        case Kept(_):
            return True
        case Builtin(_):
            return True
        case Plain(_):
            return False


def as_part(side: Side) -> Bool:
    """``_COMPARES_AS_PART``."""
    match side:
        case Method(_, _):
            return False
        case Kept(_):
            return True
        case Builtin(_):
            return False
        case Plain(_):
            return False


def unequal(op: Operator) -> Bool:
    match op:
        case Equal():
            return False
        case Differs():
            return True
        case Order():
            return False


def turned(b: Side, right_first: Bool) -> Bool:
    """``swapped``."""
    return right_first and (by_function(b) or as_part(b))


def known(a: Side, b: Side, op: Operator, right_first: Bool) -> Bool:
    if as_value(a):
        return not (unequal(op) and as_part(a)) and as_object(b)
    if unequal(op) and (not by_function(a) and (not (as_value(b) and not as_part(b)) and not plain(b))):
        return False
    return not (turned(b, right_first) and as_part(b))


def left_over(a: Side, b: Side, number: Nat) -> Nat:
    """A builtin type does not know an instance that has only what ``object`` has."""
    return 2 if (as_object(a) or as_object(b)) and (as_value(a) or as_value(b)) else number


def by_calls(a: Side, b: Side, right_first: Bool) -> Found:
    """``_compare_by_functions``, where a class has a method."""
    match (first_of(function_says(b), function_says(a)) if turned(b, right_first) else first_of(function_says(a), function_says(b))):
        case Just(value):
            return Decided(value)
        case Nothing():
            return Left((2 if by_function(b) else left_over(a, b, 3)) if by_function(a) else left_over(a, b, 4))


def functions_say(a: Side, b: Side, op: Operator, right_first: Bool) -> Found:
    """``py_instances_compare_function``, but for ``!=`` without a method."""
    if as_value(a) and as_value(b):
        return Left(5)
    if not known(a, b, op, right_first):
        return General()
    return by_calls(a, b, right_first) if by_function(a) or by_function(b) else Left(2)


def for_equal(side: Side) -> Side:
    """What compares for ``==`` where nothing but ``object`` or a builtin type does for ``!=``."""
    match side:
        case Method(_, _):
            return side
        case Kept(_):
            return side
        case Builtin(_):
            return side
        case Plain(eq):
            match eq:
                case Just(answer):
                    return Method(answer, ObjectOnly())
                case Nothing():
                    return side


def object_differs(a: Side, b: Side, right_first: Bool) -> Found:
    """``_object_differs``."""
    match functions_say(for_equal(a), for_equal(b), Equal(), right_first):
        case General():
            return General()
        case Decided(value):
            return Decided(not value)
        case Left(number):
            return Left(number)


def at_first(a: Side, b: Side, op: Operator, right_first: Bool) -> Found:
    """``py_instances_compare_function``."""
    if unequal(op) and (not by_function(a) and (not by_function(b) and (not (as_value(a) and as_value(b)) and known(a, b, op, right_first)))):
        return object_differs(a, b, right_first)
    return functions_say(a, b, op, right_first)


def compared(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool) -> Answer:
    """``py_obj_richcompare``."""
    if not direct:
        return by_methods(a, b, op, right_first, same)
    match at_first(a, b, op, right_first):
        case General():
            return by_methods(a, b, op, right_first, same)
        case Decided(value):
            return Truth(value)
        case Left(number):
            return after(a, b, op, right_first, same, 0 if number == 5 else number)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
