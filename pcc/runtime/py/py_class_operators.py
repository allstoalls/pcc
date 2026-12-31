"""The binary operators and comparisons of a value whose class a program wrote.

Language Reference 3.3.1 and 3.3.8. An instance of a subclass of int, str,
list, ... keeps the builtin value. Where the classes of both operands leave an
operator to their builtin bases, it acts on the two values: no method is looked
up by its name, no argument is bound, and the result is the plain int, str,
list, ... that CPython gives.

A class that defines the method still decides, by the general protocol. This
module adds what that protocol cannot see: a complex number, a set or a text
that is no instance answers in its turn, and a builtin sequence joins and
repeats after the number methods of the other operand.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_SET_FROZEN, PY_TYPE_BOOL, PY_TYPE_BYTEARRAY, PY_TYPE_BYTES, PY_TYPE_CLASS,
    PY_TYPE_COMPLEX, PY_TYPE_DICT, PY_TYPE_FLOAT, PY_TYPE_INT, PY_TYPE_LIST, PY_TYPE_NONE, PY_TYPE_SET,
    PY_TYPE_STR, PY_TYPE_TUPLE, PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PYSTROBJECT_BYTE_LEN_OFFSET,
)

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, global_load_ptr, is_tagged_int, load_i32, load_i64, load_ptr, null, ptr_eq, ptr_is_null, stack_alloc,
    store_i32,
)

py_binary_operator = extern("py_binary_operator", (c_ptr, c_ptr, c_int64), c_ptr)
py_bytes_concat_like = extern("py_bytes_concat_like", (c_ptr, c_ptr, c_ptr), c_ptr)
py_bytes_mod = extern("py_bytes_mod", (c_ptr, c_ptr), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_inherited_operand = extern("py_inherited_operand", (c_ptr, c_ptr, c_int64), c_ptr)
py_inherited_operands = extern("py_inherited_operands", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64)
py_instance_kept_value = extern("py_instance_kept_value", (c_ptr,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_obj_eq_value = extern("py_obj_eq_value", (c_ptr, c_ptr), c_int64)
py_obj_ge = extern("py_obj_ge", (c_ptr, c_ptr), c_int64)
py_obj_gt = extern("py_obj_gt", (c_ptr, c_ptr), c_int64)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_obj_has_index = extern("py_obj_has_index", (c_ptr,), c_int64)
py_obj_le = extern("py_obj_le", (c_ptr, c_ptr), c_int64)
py_obj_lt = extern("py_obj_lt", (c_ptr, c_ptr), c_int64)
py_obj_mul = extern("py_obj_mul", (c_ptr, c_ptr), c_ptr)
py_obj_set_slice = extern("py_obj_set_slice", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_raise_binary_type_error = extern("py_raise_binary_type_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_named_error = extern("py_raise_named_error", (c_int64, c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_sequence_join = extern("py_sequence_join", (c_ptr, c_ptr), c_ptr)
py_str_mod = extern("py_str_mod", (c_ptr, c_ptr), c_ptr)
py_user_binop_dispatch = extern("py_user_binop_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_user_special_dispatch = extern(
    "py_user_special_dispatch", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr)

# The operators that py_obj_inplace_op numbers, and divmod.
_ADD = 0
_SUBTRACT = 1
_MULTIPLY = 2
_DIVIDE = 3
_FLOOR_DIVIDE = 4
_REMAINDER = 5
_OR = 6
_AND = 7
_XOR = 8
_SHIFT_LEFT = 9
_SHIFT_RIGHT = 10
_POWER = 11
_DIVMOD = 13

# What a builtin value is to an operator.
_INTEGER = 1  # a bool too
_FLOAT = 2
_COMPLEX = 4
_TEXT = 8
_BYTES = 16  # a bytearray too
_LIST = 32
_TUPLE = 64
_SET = 128  # a frozenset too
_DICT = 256
_NONE = 512

_UNDECIDED = -2  # The methods decide.
_EXC_OVERFLOW_ERROR = 15


def _type_of(value) -> int:
    return PY_TYPE_INT if is_tagged_int(value) != 0 else load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _kind(value) -> int:
    """What an exact builtin value is, or 0 for any other object."""
    tag: int = _type_of(value)
    if tag == PY_TYPE_INT or tag == PY_TYPE_BOOL:
        return _INTEGER
    if tag == PY_TYPE_STR:
        return _TEXT
    if tag == PY_TYPE_FLOAT:
        return _FLOAT
    if tag == PY_TYPE_LIST:
        return _LIST
    if tag == PY_TYPE_TUPLE:
        return _TUPLE
    if tag == PY_TYPE_DICT:
        return _DICT
    if tag == PY_TYPE_SET:
        return _SET
    if tag == PY_TYPE_BYTES or tag == PY_TYPE_BYTEARRAY:
        return _BYTES
    if tag == PY_TYPE_COMPLEX:
        return _COMPLEX
    return _NONE if tag == PY_TYPE_NONE else 0


def _method_name(op: int):
    if op == _ADD:
        return cstr("__add__")
    if op == _SUBTRACT:
        return cstr("__sub__")
    if op == _MULTIPLY:
        return cstr("__mul__")
    if op == _DIVIDE:
        return cstr("__truediv__")
    if op == _FLOOR_DIVIDE:
        return cstr("__floordiv__")
    if op == _REMAINDER:
        return cstr("__mod__")
    if op == _OR:
        return cstr("__or__")
    if op == _AND:
        return cstr("__and__")
    if op == _XOR:
        return cstr("__xor__")
    if op == _SHIFT_LEFT:
        return cstr("__lshift__")
    if op == _SHIFT_RIGHT:
        return cstr("__rshift__")
    return cstr("__pow__") if op == _POWER else cstr("__divmod__")


def _reflected_name(op: int):
    if op == _ADD:
        return cstr("__radd__")
    if op == _SUBTRACT:
        return cstr("__rsub__")
    if op == _MULTIPLY:
        return cstr("__rmul__")
    if op == _DIVIDE:
        return cstr("__rtruediv__")
    if op == _FLOOR_DIVIDE:
        return cstr("__rfloordiv__")
    if op == _REMAINDER:
        return cstr("__rmod__")
    if op == _OR:
        return cstr("__ror__")
    if op == _AND:
        return cstr("__rand__")
    if op == _XOR:
        return cstr("__rxor__")
    if op == _SHIFT_LEFT:
        return cstr("__rlshift__")
    if op == _SHIFT_RIGHT:
        return cstr("__rrshift__")
    return cstr("__rpow__") if op == _POWER else cstr("__rdivmod__")


def _refusal(op: int):
    """The beginning of the TypeError when no method takes the operands."""
    if op == _ADD:
        return cstr("unsupported operand type(s) for +")
    if op == _SUBTRACT:
        return cstr("unsupported operand type(s) for -")
    if op == _MULTIPLY:
        return cstr("unsupported operand type(s) for *")
    if op == _DIVIDE:
        return cstr("unsupported operand type(s) for /")
    if op == _FLOOR_DIVIDE:
        return cstr("unsupported operand type(s) for //")
    if op == _REMAINDER:
        return cstr("unsupported operand type(s) for %")
    if op == _OR:
        return cstr("unsupported operand type(s) for |")
    if op == _AND:
        return cstr("unsupported operand type(s) for &")
    if op == _XOR:
        return cstr("unsupported operand type(s) for ^")
    if op == _SHIFT_LEFT:
        return cstr("unsupported operand type(s) for <<")
    if op == _SHIFT_RIGHT:
        return cstr("unsupported operand type(s) for >>")
    if op == _POWER:
        return cstr("unsupported operand type(s) for ** or pow()")
    return cstr("unsupported operand type(s) for divmod()")


def _takes(op: int, left: int, right: int) -> int:
    """Whether the builtin types compute ``left <op> right`` for values of
    these kinds. A pair that they refuse needs the names of the classes in
    its error, and ``text % value`` has a way of its own."""
    if left == 0 or right == 0:
        return 0
    both: int = left | right
    if both < _TEXT:
        if op < _FLOOR_DIVIDE or op == _POWER:
            return 1
        if op == _FLOOR_DIVIDE or op == _REMAINDER or op == _DIVMOD:
            return 1 if both < _COMPLEX else 0
        return 1 if both == _INTEGER else 0
    if op == _MULTIPLY:
        sequence: int = both - _INTEGER if left == _INTEGER or right == _INTEGER else 0
        return 1 if sequence == _TEXT or sequence == _BYTES or sequence == _LIST or sequence == _TUPLE else 0
    if left != right:
        return 0
    if op == _ADD:
        return 1 if left <= _TUPLE else 0
    if op == _OR and left == _DICT:
        return 1
    return 1 if left == _SET and (op == _SUBTRACT or op == _OR or op == _AND or op == _XOR) else 0


def _fits(op: int, value, kept) -> int:
    """0 for an instance with a large int in a repetition: the error about its
    size names the class."""
    if op != _MULTIPLY or is_tagged_int(kept) != 0 or ptr_eq(value, kept) != 0:
        return 1
    return 1 if _kind(kept) != _INTEGER else 0


def _items_source(value, kept):
    """What a merge reads for the dict ``value``, which keeps ``kept``: the
    instance itself, by keys() and [], if its class has its own __iter__."""
    return kept if ptr_is_null(py_inherited_operand(value, cstr("__iter__"), 0)) == 0 else value


def _of_dicts(a, b, left, right):
    result = py_dict_new()
    if ptr_is_null(result) == 0:
        py_dict_update(result, _items_source(a, left))
        if py_err_occurred() == 0:
            py_dict_update(result, _items_source(b, right))
        if py_err_occurred() != 0:
            py_decref(result)
            return null()
    return result


def _of_values(a, b, left, right, op: int):
    """``a <op> b`` by the builtin values ``left`` and ``right`` that _takes accepts."""
    if _kind(left) < _SET:
        return py_binary_operator(left, right, op)  # It runs no code of the program.
    # A key's methods can drop every other reference to an operand.
    py_incref(a)
    py_incref(b)
    if op == _OR and _kind(left) == _DICT:
        result = _of_dicts(a, b, left, right)
    else:
        result = py_binary_operator(left, right, op)
    py_decref(b)
    py_decref(a)
    return result


@c_abi_export("py_class_binary")
def py_class_binary(a, b, op: int):
    """``a <op> b`` where the class of an operand may define the operator: NEW,
    or NULL with an exception. ``op`` is the number of the in-place operator
    (py_obj_inplace_op), or 13 for divmod()."""
    name = _method_name(op)
    rname = _reflected_name(op)
    parts = stack_alloc(2 * C_POINTER_SIZE)
    if py_inherited_operands(a, b, name, rname, 1 if op == _ADD else 0, parts) != 0:
        left = load_ptr(parts, 0)
        right = load_ptr(parts, C_POINTER_SIZE)
        if _takes(op, _kind(left), _kind(right)) != 0 and _fits(op, a, left) != 0 and _fits(op, b, right) != 0:
            return _of_values(a, b, left, right, op)
    if op == _ADD:
        if ptr_is_null(_joining_sequence(a)) == 0:
            return _join(a, b)
    elif op == _MULTIPLY:
        if ptr_is_null(_repeated_sequence(a)) == 0:
            return _repeat(a, b, rname)
        if ptr_is_null(_repeated_sequence(b)) == 0:
            return _repeat(b, a, name)
    elif op == _REMAINDER:
        template = py_inherited_operand(a, name, 0)
        if ptr_is_null(template) == 0 and (_kind(template) == _TEXT or _kind(template) == _BYTES):
            if ptr_is_null(py_inherited_operand(a, rname, 0)) == 0 and _formats_first(b) == 0:
                return py_text_format(a, template, b)
    if _answers_itself(a, op) != 0:
        return _value_and_class(a, b, op, rname)
    if _answers_itself(b, op) != 0:
        return _class_and_value(a, b, op, name)
    return py_user_binop_dispatch(a, b, name, rname, _refusal(op))


def _answers_itself(value, op: int) -> int:
    """Whether ``value`` is a complex number, a set or a text and no instance:
    the general protocol has no methods for one of these."""
    kind: int = _kind(value)
    if kind == _COMPLEX:
        return 1
    if op == _ADD or op == _MULTIPLY:
        return 0  # A sequence has no number method for these.
    return 1 if kind == _SET or kind == _TEXT or kind == _BYTES else 0


def _type_takes(op: int, owner, left, right) -> int:
    """Whether the type of the builtin value ``owner`` computes ``left <op> right``."""
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        return 0
    kind: int = _kind(owner)
    if op == _REMAINDER and (kind == _TEXT or kind == _BYTES):
        return 1 if _type_of(left) == _type_of(owner) else 0
    return _takes(op, _kind(left), _kind(right))


def _by_type(a, b, left, right, op: int):
    if op == _REMAINDER and (_kind(left) == _TEXT or _kind(left) == _BYTES):
        return py_text_format(a, left, b)
    return _of_values(a, b, left, right, op)


def _one_type(left, right) -> int:
    """Whether two builtin values, of which either may be NULL, have one type."""
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0 or _type_of(left) != _type_of(right):
        return 0
    if _type_of(left) != PY_TYPE_SET:
        return 1
    flags: int = load_i32(left, PYOBJECTHEADER_FLAGS_OFFSET) ^ load_i32(right, PYOBJECTHEADER_FLAGS_OFFSET)
    return 1 if (flags & PY_FLAG_SET_FROZEN) == 0 else 0


def _asked(value, name, other, answered):
    """``type(value).name(value, other)``: NEW, or NULL with an exception.
    NULL and 0 in ``answered`` when there is no such method or it returned
    NotImplemented."""
    return py_user_special_dispatch(value, name, other, null(), 1, 7, null(), answered)


def _value_and_class(a, b, op: int, rname):
    """``a <op> b`` for a builtin value ``a`` and an instance ``b``. The type
    of ``a`` answers first, unless the class of ``b`` derives from it."""
    kept = py_instance_kept_value(b)
    answered = stack_alloc(8)
    derived: int = _one_type(a, kept)
    if derived == 0 and _type_takes(op, a, a, kept) != 0:
        return _by_type(a, b, a, kept, op)
    py_incref(a)
    py_incref(b)
    result = _asked(b, rname, a, answered)
    if load_i64(answered, 0) == 0:
        if derived != 0 and _type_takes(op, a, a, kept) != 0:
            result = _by_type(a, b, a, kept, op)
        else:
            result = py_raise_binary_type_error(_refusal(op), a, b)
    py_decref(b)
    py_decref(a)
    return result


def _class_and_value(a, b, op: int, name):
    """``a <op> b`` for an instance ``a`` and a builtin value ``b``."""
    answered = stack_alloc(8)
    py_incref(a)
    py_incref(b)
    result = _asked(a, name, b, answered)
    if load_i64(answered, 0) == 0:
        kept = py_instance_kept_value(a)
        if _type_takes(op, b, kept, b) != 0:
            result = _by_type(a, b, kept, b, op)
        else:
            result = py_raise_binary_type_error(_refusal(op), a, b)
    py_decref(b)
    py_decref(a)
    return result


def _joining_sequence(value):
    """The builtin sequence (borrowed) that ``value`` is, or that it keeps when
    its class has neither __add__ nor __radd__ of its own; NULL otherwise."""
    kept = py_inherited_operand(value, cstr("__add__"), 0)
    if ptr_is_null(kept) != 0 or _kind(kept) < _TEXT or _kind(kept) > _TUPLE:
        return null()
    return kept if ptr_is_null(py_inherited_operand(value, cstr("__radd__"), 1)) == 0 else null()


def _repeated_sequence(value):
    """As _joining_sequence, for ``*``."""
    kept = py_inherited_operand(value, cstr("__mul__"), 0)
    if ptr_is_null(kept) != 0 or _kind(kept) < _TEXT or _kind(kept) > _TUPLE:
        return null()
    return kept if ptr_is_null(py_inherited_operand(value, cstr("__rmul__"), 0)) == 0 else null()


@c_abi_export("py_class_has_method")
def py_class_has_method(value, name) -> int:
    """Whether a class of the program may define the method ``name`` of
    ``value``: not for a builtin value, nor where the class leaves it to a
    builtin base or no class has it."""
    if is_tagged_int(value) != 0:
        return 0
    if _type_of(value) == PY_TYPE_CLASS:
        return 1
    return 1 if ptr_is_null(py_inherited_operand(value, name, 1)) != 0 else 0


@c_abi_export("py_class_multiplies")
def py_class_multiplies(value) -> int:
    """Whether a class of the program gives ``value`` a number method for ``*``.
    With one of the two names, the inherited other one is a number method too."""
    if py_class_has_method(value, cstr("__mul__")) != 0:
        return 1
    return py_class_has_method(value, cstr("__rmul__"))


def _join(a, b):
    """``a + b`` for a builtin sequence ``a`` or an instance that keeps one. A
    sequence joins after the number methods, and only ``b`` can have one."""
    if py_class_has_method(b, cstr("__radd__")) != 0:
        answered = stack_alloc(8)
        result = _asked(b, cstr("__radd__"), a, answered)
        if load_i64(answered, 0) != 0:
            return result
    # The method may have changed either operand.
    left = _joining_sequence(a)
    if ptr_is_null(left) != 0:
        return py_raise_binary_type_error(_refusal(_ADD), a, b)
    if _kind(left) == _BYTES:
        return py_bytes_concat_like(left, b, a)
    right = py_instance_kept_value(b)
    if ptr_is_null(right) == 0 and _kind(right) == _kind(left):
        return py_binary_operator(left, right, _ADD)
    return py_sequence_join(left, b)


def _repeat(value, count, method):
    """``value * count`` or ``count * value`` for a builtin sequence ``value``
    or an instance that keeps one, after the number method of ``count``."""
    if py_class_multiplies(count) != 0:
        answered = stack_alloc(8)
        result = _asked(count, method, value, answered)
        if load_i64(answered, 0) != 0:
            return result
    # The method may have changed either operand.
    sequence = _repeated_sequence(value)
    if ptr_is_null(sequence) != 0:
        return py_raise_binary_type_error(_refusal(_MULTIPLY), value, count)
    return py_sequence_repeated(sequence, count)


@c_abi_export("py_sequence_repeated")
def py_sequence_repeated(sequence, count):
    """The exact sequence ``count`` times, as an operator repeats it: NEW, or
    NULL with an exception. No number method is asked."""
    if py_obj_has_index(count) == 0:
        return py_raise_type_named_error(cstr("can't multiply sequence by non-int of type '"), count, cstr("'"))
    return py_sequence_times(sequence, count)


@c_abi_export("py_sequence_times")
def py_sequence_times(sequence, count):
    """As py_sequence_repeated, for the members __mul__ and __rmul__: a count
    that is no integer has the error of the index protocol."""
    number = py_obj_index(count)
    if ptr_is_null(number) != 0:
        return null()
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    py_int_to_i64(number, overflow)
    if load_i32(overflow, 0) != 0:
        result = py_raise_named_error(
            _EXC_OVERFLOW_ERROR, cstr("cannot fit '"), count, cstr("' into an index-sized integer"))
    else:
        result = py_obj_mul(sequence, number)
    py_decref(number)
    return result


@c_abi_export("py_sequence_repeat_in_place")
def py_sequence_repeat_in_place(sequence, count, member: int) -> int:
    """Repeats the items of the exact list or bytearray ``sequence``, by the
    operator ``*=`` or, with ``member``, by __imul__: 0, or -1 with an exception."""
    repeated = py_sequence_repeated(sequence, count) if member == 0 else py_sequence_times(sequence, count)
    if ptr_is_null(repeated) != 0:
        return -1
    none = global_load_ptr("py_None")
    py_obj_set_slice(sequence, none, none, none, repeated)
    py_decref(repeated)
    return -1 if py_err_occurred() != 0 else 0


def _formats_first(b) -> int:
    """Whether ``b`` is a text whose class has its own __rmod__: the general
    protocol asks it before the template if it derives from its type."""
    kept = py_instance_kept_value(b)
    if ptr_is_null(kept) != 0 or (_kind(kept) != _TEXT and _kind(kept) != _BYTES):
        return 0
    return py_class_has_method(b, cstr("__rmod__"))


@c_abi_export("py_text_format")
def py_text_format(a, template, b):
    """``a % b`` for the exact str, bytes or bytearray ``template`` that ``a``
    is or keeps. A str that has no % and is not empty is the result itself."""
    py_incref(a)
    py_incref(b)
    result = py_str_mod(template, b) if _kind(template) == _TEXT else py_bytes_mod(template, b)
    if (ptr_is_null(result) == 0 and ptr_eq(result, template) != 0 and ptr_eq(a, template) == 0
            and load_i64(template, PYSTROBJECT_BYTE_LEN_OFFSET) != 0):
        py_incref(a)
        py_decref(result)
        result = a
    py_decref(b)
    py_decref(a)
    return result


def _comparison_name(op: int):
    if op == 0:
        return cstr("__lt__")
    if op == 1:
        return cstr("__le__")
    if op == 2:
        return cstr("__eq__")
    if op == 3:
        return cstr("__ne__")
    return cstr("__gt__") if op == 4 else cstr("__ge__")


def _comparison_reflection(op: int):
    if op == 0:
        return cstr("__gt__")
    if op == 1:
        return cstr("__ge__")
    if op == 2:
        return cstr("__eq__")
    if op == 3:
        return cstr("__ne__")
    return cstr("__lt__") if op == 4 else cstr("__le__")


@c_abi_export("py_class_compare")
def py_class_compare(a, b, op: int) -> int:
    """``a <op> b`` (0 to 5: < <= == != > >=) where the classes of both
    operands leave the methods to builtin bases: 1 or 0, and 0 with an
    exception. -2, with nothing called, when the methods decide or the
    builtin types do not order the two values."""
    parts = stack_alloc(2 * C_POINTER_SIZE)
    if py_inherited_operands(a, b, _comparison_name(op), _comparison_reflection(op), 0, parts) == 0:
        return _UNDECIDED
    left = load_ptr(parts, 0)
    right = load_ptr(parts, C_POINTER_SIZE)
    left_kind: int = _kind(left)
    right_kind: int = _kind(right)
    if left_kind == 0 or right_kind == 0 or (ptr_eq(left, a) != 0 and ptr_eq(right, b) != 0):
        return _UNDECIDED
    if op != 2 and op != 3 and (left_kind | right_kind) >= _COMPLEX:
        if left_kind != right_kind or left_kind == _COMPLEX or left_kind > _SET:
            return _UNDECIDED
    # The methods of an item can drop every other reference to an operand.
    items: int = 1 if (left_kind | right_kind) >= _LIST else 0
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
