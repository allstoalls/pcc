"""cell: a variable that functions share, as their ``__closure__`` shows it.

Compiled code keeps such a variable in a list of one item (hoist_boxing.py)
that every function using it holds. A cell object is a view of that list, so
what it reads and stores is the variable itself. The list's item is NULL while
the variable has no value, and in the lists of source that the evaluator runs
(pcc/stdlib/_pcc_eval.py) an object that the cell knows: its field 1, None in
the cells of compiled code.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_TYPE_CEXT_TAG_BASE, PY_TYPE_INSTANCE, PY_TYPE_USER_CLASS_START,
    PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i64, cstr, define_global_null_ptr_array, global_addr,
    global_load_ptr, int_to_ptr, is_tagged_int, load_i32, load_ptr, null, ptr_add, ptr_eq, ptr_is_null, ptr_to_int,
    stack_alloc, store_ptr, strlen,
)

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_class_mark_slots_only = extern("py_class_mark_slots_only", (c_ptr,), c_void)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_identity_hex = extern("py_identity_hex", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_get_field = extern("py_instance_get_field", (c_ptr, c_int32), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_set_field = extern("py_instance_set_field", (c_ptr, c_int32, c_ptr), c_void)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_getitem = extern("py_list_getitem", (c_ptr, c_int64), c_ptr)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_set = extern("py_list_set", (c_ptr, c_int64, c_ptr), c_void)
py_obj_richcompare = extern("py_obj_richcompare", (c_ptr, c_ptr, c_int64), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)

define_global_null_ptr_array("pcc_cell_class", 1)

# Members 0 to 5 are the comparisons, in py_obj_richcompare's order.
_COMPARISONS = 6
_REPR = 6
_GET = 7
_SET = 8
_DELETE = 9


@c_abi_export("pcc_is_cell")
def pcc_is_cell(value) -> int:
    address: int = atomic_load_i64(global_addr("pcc_cell_class"), 0, "acquire")
    if address == 0 or ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    cls = pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))
    return 1 if ptr_to_int(cls) == address else 0


def _member_name(member: int):
    if member == 0:
        return cstr("__lt__")
    if member == 1:
        return cstr("__le__")
    if member == 2:
        return cstr("__eq__")
    if member == 3:
        return cstr("__ne__")
    if member == 4:
        return cstr("__gt__")
    if member == 5:
        return cstr("__ge__")
    if member == _REPR:
        return cstr("__repr__")
    return cstr("cell_contents")


def _joined(head, tail):
    """``head + tail``, taking over both; NULL if either is."""
    result = null()
    if ptr_is_null(head) == 0 and ptr_is_null(tail) == 0:
        result = py_str_concat(head, tail)
    if ptr_is_null(head) == 0:
        py_decref(head)
    if ptr_is_null(tail) == 0:
        py_decref(tail)
    return result


def _text(value):
    return py_str_new(value, strlen(value))


@c_abi_export("py_cell_contents")
def py_cell_contents(cell):
    """The NEW value of a cell, or NULL without an exception when it is empty."""
    held = py_instance_get_field(cell, 0)
    if ptr_is_null(held) != 0:
        return null()
    value = py_list_getitem(held, 0)
    py_decref(held)
    if ptr_is_null(value) == 0:
        empty = _cell_empty(cell)
        if ptr_is_null(empty) == 0:
            py_decref(empty)
            if ptr_eq(value, empty) != 0:
                py_decref(value)
                return null()
    return value


def _cell_empty(cell):
    """What the list holds while the variable has no value: NEW, or NULL."""
    empty = py_instance_get_field(cell, 1)
    if ptr_is_null(empty) == 0 and ptr_eq(empty, global_load_ptr("py_None")) != 0:
        py_decref(empty)
        return null()
    return empty


def _cell_items(cell):
    """NEW ``(value,)``, or ``()`` for an empty cell, which is less than any other."""
    value = py_cell_contents(cell)
    if ptr_is_null(value) != 0:
        return py_tuple_new(0)
    items = py_tuple_new(1)
    if ptr_is_null(items) == 0:
        py_tuple_set_item(items, 0, value)
    py_decref(value)
    return items


def _cell_compare(cell, other, operation: int):
    result = global_load_ptr("py_NotImplemented")
    if pcc_is_cell(other) == 0:
        py_incref(result)
        return result
    result = null()
    left = _cell_items(cell)
    right = _cell_items(other)
    if ptr_is_null(left) == 0 and ptr_is_null(right) == 0:
        result = py_obj_richcompare(left, right, operation)
    if ptr_is_null(left) == 0:
        py_decref(left)
    if ptr_is_null(right) == 0:
        py_decref(right)
    return result


def _cell_repr(cell):
    text = _joined(_joined(_text(cstr("<cell at ")), py_identity_hex(cell)), _text(cstr(": ")))
    value = py_cell_contents(cell)
    if ptr_is_null(value) != 0:
        return _joined(text, _text(cstr("empty>")))
    text = _joined(_joined(text, py_obj_type_name(value)), _text(cstr(" object at ")))
    text = _joined(text, py_identity_hex(value))
    py_decref(value)
    return _joined(text, _text(cstr(">")))


def _cell_answer(cell, slots, member: int):
    if member == _REPR:
        return _cell_repr(cell)
    if member == _GET:
        value = py_cell_contents(cell)
        if ptr_is_null(value) != 0 and py_err_occurred() == 0:
            py_raise_owned(py_exc_new(2, cstr("Cell is empty")))
        return value
    if member == _DELETE:
        value = _cell_empty(cell)
    else:
        value = py_tuple_get(load_ptr(slots, C_POINTER_SIZE), 0)
    if member < _COMPARISONS:
        result = _cell_compare(cell, value, member)
        py_decref(value)
        return result
    held = py_instance_get_field(cell, 0)
    if ptr_is_null(held) == 0:
        py_list_set(held, 0, value)
        py_decref(held)
    if ptr_is_null(value) == 0:
        py_decref(value)
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


def _cell_call(args, member: int):
    """One call of a member of the class."""
    name = _member_name(member)
    slots = stack_alloc(3 * C_POINTER_SIZE)
    expected: int = 1 if member < _COMPARISONS or member == _SET else 0
    result = null()
    if py_builtin_member_begin(args, slots, cstr("cell"), name, 0, expected) == 0:
        cell = load_ptr(slots, 0)
        if pcc_is_cell(cell) == 0:
            py_builtin_member_receiver_error(0, cstr("cell"), name, cell)
        else:
            result = _cell_answer(cell, slots, member)
    py_builtin_member_end(slots)
    return result


def _lt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, 0)


def _le_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, 1)


def _eq_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, 2)


def _ne_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, 3)


def _gt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, 4)


def _ge_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, 5)


def _repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, _REPR)


def _get_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, _GET)


def _set_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, _SET)


def _delete_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _cell_call(args, _DELETE)


def _member_function(captures, member: int):
    # Each entry must appear in its own call: the compiler emits a function
    # address only there.
    name = _member_name(member)
    if member == 0:
        return py_func_new_bound(_lt_entry, captures, name, null())
    if member == 1:
        return py_func_new_bound(_le_entry, captures, name, null())
    if member == 2:
        return py_func_new_bound(_eq_entry, captures, name, null())
    if member == 3:
        return py_func_new_bound(_ne_entry, captures, name, null())
    if member == 4:
        return py_func_new_bound(_gt_entry, captures, name, null())
    if member == 5:
        return py_func_new_bound(_ge_entry, captures, name, null())
    if member == _REPR:
        return py_func_new_bound(_repr_entry, captures, name, null())
    if member == _GET:
        return py_func_new_bound(_get_entry, captures, name, null())
    if member == _SET:
        return py_func_new_bound(_set_entry, captures, name, null())
    return py_func_new_bound(_delete_entry, captures, name, null())


def _class_add(cls, name, value) -> int:
    """Set a class attribute, taking over ``value``."""
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, name, value)
    py_decref(value)
    return status


def _class_new():
    fields = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(fields, 0, cstr("_held"))
    store_ptr(fields, C_POINTER_SIZE, cstr("_empty"))
    cls = py_class_new_builtin(cstr("cell"), null(), 0, fields, 2)
    captures = py_builtin_member_captures()
    if ptr_is_null(cls) != 0 or ptr_is_null(captures) != 0:
        return null()
    status: int = 0
    member: int = 0
    while member <= _REPR:
        status = status | _class_add(cls, _member_name(member), _member_function(captures, member))
        member = member + 1
    none = global_load_ptr("py_None")
    py_incref(none)
    status = status | _class_add(cls, cstr("__hash__"), none)
    getter = _member_function(captures, _GET)
    setter = _member_function(captures, _SET)
    deleter = _member_function(captures, _DELETE)
    py_decref(captures)
    if ptr_is_null(getter) != 0 or ptr_is_null(setter) != 0 or ptr_is_null(deleter) != 0:
        return null()
    status = status | _class_add(cls, cstr("cell_contents"), py_property_new(getter, setter, deleter))
    py_decref(getter)
    py_decref(setter)
    py_decref(deleter)
    if status != 0:
        return null()
    py_class_mark_slots_only(cls)
    return cls


@c_abi_export("py_cell_class")
def py_cell_class():
    """types.CellType, borrowed: immortal and made once."""
    slot = global_addr("pcc_cell_class")
    address: int = atomic_load_i64(slot, 0, "acquire")
    if address == 0:
        made = _class_new()
        if ptr_is_null(made) != 0:
            return null()
        # A builtin class is immortal, so one that loses the race needs no
        # release.
        address = atomic_cas_i64(slot, 0, 0, ptr_to_int(made), "acq_rel", "acquire")
        if address == 0:
            return made
    return int_to_ptr(address)


@c_abi_export("py_cell_of")
def py_cell_of(held):
    """NEW cell object of the variable in the list ``held``."""
    cls = py_cell_class()
    if ptr_is_null(cls) != 0:
        return null()
    cell = py_instance_new(cls)
    if ptr_is_null(cell) == 0:
        py_instance_set_field(cell, 0, held)
        py_instance_set_field(cell, 1, global_load_ptr("py_None"))
    return cell


@c_abi_export("py_source_cell_of")
def py_source_cell_of(held, empty):
    """The same for a variable of the evaluator, which has no value while the
    list holds ``empty``."""
    cell = py_cell_of(held)
    if ptr_is_null(cell) == 0:
        py_instance_set_field(cell, 1, empty)
    return cell


@c_abi_export("py_source_cell_variable")
def py_source_cell_variable(cell):
    """The NEW list of a cell that py_source_cell_of made, None for another."""
    empty = _cell_empty(cell)
    if ptr_is_null(empty) == 0:
        py_decref(empty)
        return py_instance_get_field(cell, 0)
    result = global_load_ptr("py_None")
    py_incref(result)
    return result


@c_abi_export("py_cell_new")
def py_cell_new(value):
    """NEW cell object of a variable of its own that holds ``value``, or
    nothing for NULL."""
    held = py_list_new(1)
    if ptr_is_null(held) != 0:
        return null()
    py_list_append(held, value)
    cell = py_cell_of(held)
    py_decref(held)
    return cell


@c_abi_export("py_cell_variable")
def py_cell_variable(cell):
    """The NEW list that holds a cell's variable."""
    return py_instance_get_field(cell, 0)
