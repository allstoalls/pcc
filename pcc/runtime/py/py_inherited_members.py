"""A method that a class inherits from a builtin type, on the value that its
instance keeps.

``Table(dict)().get(key)`` finds dict's member ``get``. That function takes
``(self, *args, **kwargs)``: the ordinary call binds a tuple and a dict for it,
and it looks for the dict that ``self`` keeps, counts the arguments and takes
them out of the tuple. For the usual arguments all of this is known before.
``pcc_inherited_member_call_roots`` takes the kept value and the roots of the
arguments, and calls the same kernel as the member does.

A member that it knows has a descriptor in the word of its vector descriptor:
the number of its operation, and a number of formals that no vector call takes,
so every other reader of that word leaves the function to the ordinary call.
With any other number or type of the arguments, and before the instance has its
value, nothing has happened and the ordinary call answers, with its errors.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_FUNC_AUTO_PARK, PY_FLAG_FUNC_CONTINUATION_FACTORY, PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_DICT, PY_TYPE_FUNC, PY_TYPE_INSTANCE, PY_TYPE_LIST, PY_TYPE_SET, PY_TYPE_STR, PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START, PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET, PYTUPLEOBJECT_ITEMS_OFFSET, PYTUPLEOBJECT_LEN_OFFSET,
)

from pcc import i64
from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, define_global_i32, define_global_null_ptr_array, global_addr, global_load_ptr, is_tagged_int, load_i32,
    load_i64, load_ptr, null, ptr_add, ptr_eq, ptr_is_null, stack_alloc, store_i64, store_ptr, strlen, untag_int,
)

pcc_container_subclass_init = extern(
    "pcc_container_subclass_init", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64)
pcc_class_instance_builtin_payload_slot = extern(
    "pcc_class_instance_builtin_payload_slot", (c_ptr, c_ptr), c_ptr)
pcc_exception_keep = extern("pcc_exception_keep", (c_ptr, c_ptr, c_int64), c_int64)
pcc_dict_copy_of_receiver = extern("pcc_dict_copy_of_receiver", (c_ptr, c_ptr), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_pointer_is_managed = extern("pcc_gc_pointer_is_managed", (c_ptr,), c_int64)
pcc_gc_publish_owned_root = extern("pcc_gc_publish_owned_root", (c_ptr,), c_int64)
pcc_is_instance_bound_method = extern("pcc_is_instance_bound_method", (c_ptr,), c_int64)
pcc_str_member_direct = extern("pcc_str_member_direct", (c_int64, c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_clear = extern("py_dict_clear", (c_ptr,), c_void)
py_dict_contains = extern("py_dict_contains", (c_ptr, c_ptr), c_int64)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_get_default_slots = extern("py_dict_get_default_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_dict_getitem = extern("py_dict_getitem", (c_ptr, c_ptr), c_ptr)
py_dict_payload = extern("py_dict_payload", (c_ptr,), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_popitem = extern("py_dict_popitem", (c_ptr,), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_setdefault_slots = extern("py_dict_setdefault_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_dict_subclass_getitem = extern("py_dict_subclass_getitem", (c_ptr, c_ptr), c_ptr)
py_dict_take = extern("py_dict_take", (c_ptr, c_ptr), c_ptr)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_dict_view_new = extern("py_dict_view_new", (c_ptr, c_int64), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_init = extern("py_exc_init", (c_ptr, c_int64, c_ptr, c_ptr), c_int64)
py_exc_member_family = extern("py_exc_member_family", (c_ptr,), c_int64)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_exc_state = extern("py_exc_state", (c_ptr,), c_ptr)
py_func_set_vector_entry = extern("py_func_set_vector_entry", (c_ptr, c_ptr), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_clear = extern("py_list_clear", (c_ptr,), c_void)
py_list_copy = extern("py_list_copy", (c_ptr,), c_ptr)
py_list_count = extern("py_list_count", (c_ptr, c_ptr), c_int64)
py_list_extend = extern("py_list_extend", (c_ptr, c_ptr), c_void)
py_list_index_range = extern("py_list_index_range", (c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_list_insert = extern("py_list_insert", (c_ptr, c_int64, c_ptr), c_void)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_payload = extern("py_list_payload", (c_ptr,), c_ptr)
py_list_pop = extern("py_list_pop", (c_ptr, c_int64), c_ptr)
py_list_remove = extern("py_list_remove", (c_ptr, c_ptr), c_void)
py_list_reverse = extern("py_list_reverse", (c_ptr,), c_void)
py_list_sort_call = extern("py_list_sort_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_assign_subscript = extern("py_obj_assign_subscript", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_delete_subscript = extern("py_obj_delete_subscript", (c_ptr, c_ptr), c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_subscript = extern("py_obj_subscript", (c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_void)
py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_set_call_method_slots = extern("py_set_call_method_slots", (c_ptr, c_int64, c_ptr, c_ptr, c_ptr), c_int64)
py_set_clear = extern("py_set_clear", (c_ptr,), c_void)
py_set_from_iterable = extern("py_set_from_iterable", (c_ptr,), c_ptr)
py_set_is_frozen = extern("py_set_is_frozen", (c_ptr,), c_int64)
py_set_isdisjoint = extern("py_set_isdisjoint", (c_ptr, c_ptr), c_int64)
py_set_issubset = extern("py_set_issubset", (c_ptr, c_ptr), c_int64)
py_set_issuperset = extern("py_set_issuperset", (c_ptr, c_ptr), c_int64)
py_set_len = extern("py_set_len", (c_ptr,), c_int64)
py_set_payload = extern("py_set_payload", (c_ptr,), c_ptr)
py_set_pop = extern("py_set_pop", (c_ptr,), c_ptr)
py_set_remove = extern("py_set_remove", (c_ptr, c_ptr), c_int64)
py_set_remove_key = extern("py_set_remove_key", (c_ptr, c_ptr), c_int64)
py_str_len = extern("py_str_len", (c_ptr,), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_count = extern("py_tuple_count", (c_ptr, c_ptr), c_int64)
py_tuple_getitem = extern("py_tuple_getitem", (c_ptr, c_int64), c_ptr)
py_tuple_index_range = extern("py_tuple_index_range", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_tuple_iter_new = extern("py_tuple_iter_new", (c_ptr,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_of_values = extern("py_tuple_of_values", (c_ptr, c_int64, c_int64), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)

# As in py_func: a function's words, and those of its vector descriptor.
_FUNC_VECTOR_DESCRIPTOR_OFFSET = 48
_FUNC_CAPTURES_OFFSET = 64
_FUNC_SELF_OFFSET = 80
_DESCRIPTOR_OPERATION = 0
_DESCRIPTOR_FORMALS = 8

# More formals than a vector frame has words for.
_MEMBER_FORMALS = 255

# frozenset has no tag of its own, as in py_class_members.
_FROZENSET_CLASS_TAG = -6

# Each owner has a block of 32 operations. tuple's and str's have the numbers
# of their own modules in it; list's, dict's, set's and frozenset's begin with
# those of what every container has.
_OWNER_BLOCK = 32
_OF_LIST = 32
_OF_DICT = 64
_OF_SET = 96
_OF_FROZENSET = 128
_OF_TUPLE = 160
_OF_STR = 192
# The last block has the __init__ of the builtin exception classes with one of
# their own, by the tag of the class.
_OF_EXCEPTION = 224
define_global_null_ptr_array("pcc_inherited_member_descriptors", 576)

_LEN = 1
_ITER = 2
_GETITEM = 3
_CONTAINS = 4
_SETITEM = 5
_DELITEM = 6
_CLEAR = 7
_COPY = 8
_POP = 9
_FIRST_OWN = 10

# After the numbers of list, dict and set.
_INIT = 24

_LIST_APPEND = 10
_LIST_EXTEND = 11
_LIST_INSERT = 12
_LIST_REMOVE = 13
_LIST_INDEX = 14
_LIST_COUNT = 15
_LIST_REVERSE = 16
_LIST_SORT = 17

_DICT_GET = 10
_DICT_SETDEFAULT = 11
_DICT_KEYS = 12
_DICT_VALUES = 13
_DICT_ITEMS = 14
_DICT_UPDATE = 15
_DICT_POPITEM = 16

_SET_ADD = 10
_SET_DISCARD = 11
_SET_REMOVE = 12
_SET_ISSUBSET = 13
_SET_ISSUPERSET = 14
_SET_ISDISJOINT = 15
# The algebra, in the order of py_set_call_method_slots.
_SET_UNION = 16
_SET_LAST = 23

_TUPLE_LEN = 1
_TUPLE_ITER = 2
_TUPLE_GETITEM = 3
_TUPLE_CONTAINS = 4
_TUPLE_COUNT = 16
_TUPLE_INDEX = 17

_STR_LEN = 4

define_global_i32("pcc_inherited_member_inputs_map", -3)


def _owner_block(tag: int) -> int:
    if tag == PY_TYPE_LIST:
        return _OF_LIST
    if tag == PY_TYPE_DICT:
        return _OF_DICT
    if tag == PY_TYPE_SET:
        return _OF_SET
    if tag == _FROZENSET_CLASS_TAG:
        return _OF_FROZENSET
    if tag == PY_TYPE_TUPLE:
        return _OF_TUPLE
    return _OF_STR


@c_abi_export("pcc_inherited_member_note")
def pcc_inherited_member_note(function, tag: int, operation: int) -> None:
    """``function`` is ``operation`` of the builtin type with ``tag``."""
    _note_number(function, _owner_block(tag) + operation)


def _note_number(function, number: int) -> None:
    descriptor = ptr_add(global_addr("pcc_inherited_member_descriptors"), number * 2 * C_POINTER_SIZE)
    store_i64(descriptor, _DESCRIPTOR_OPERATION, number)
    store_i64(descriptor, _DESCRIPTOR_FORMALS, _MEMBER_FORMALS)
    py_func_set_vector_entry(function, descriptor)


def _container_operation_name(operation: int):
    if operation == _LEN:
        return cstr("__len__")
    if operation == _ITER:
        return cstr("__iter__")
    if operation == _GETITEM:
        return cstr("__getitem__")
    if operation == _CONTAINS:
        return cstr("__contains__")
    if operation == _SETITEM:
        return cstr("__setitem__")
    if operation == _DELITEM:
        return cstr("__delitem__")
    if operation == _CLEAR:
        return cstr("clear")
    if operation == _COPY:
        return cstr("copy")
    return cstr("pop")


def _list_operation_name(operation: int):
    if operation == _LIST_APPEND:
        return cstr("append")
    if operation == _LIST_EXTEND:
        return cstr("extend")
    if operation == _LIST_INSERT:
        return cstr("insert")
    if operation == _LIST_REMOVE:
        return cstr("remove")
    if operation == _LIST_INDEX:
        return cstr("index")
    if operation == _LIST_COUNT:
        return cstr("count")
    if operation == _LIST_REVERSE:
        return cstr("reverse")
    if operation == _LIST_SORT:
        return cstr("sort")
    return null()


def _dict_operation_name(operation: int):
    if operation == _DICT_GET:
        return cstr("get")
    if operation == _DICT_SETDEFAULT:
        return cstr("setdefault")
    if operation == _DICT_KEYS:
        return cstr("keys")
    if operation == _DICT_VALUES:
        return cstr("values")
    if operation == _DICT_ITEMS:
        return cstr("items")
    if operation == _DICT_UPDATE:
        return cstr("update")
    if operation == _DICT_POPITEM:
        return cstr("popitem")
    return null()


def _set_operation_name(operation: int):
    if operation == _SET_ADD:
        return cstr("add")
    if operation == _SET_DISCARD:
        return cstr("discard")
    if operation == _SET_REMOVE:
        return cstr("remove")
    if operation == _SET_ISSUBSET:
        return cstr("issubset")
    if operation == _SET_ISSUPERSET:
        return cstr("issuperset")
    if operation == _SET_ISDISJOINT:
        return cstr("isdisjoint")
    if operation == _SET_UNION:
        return cstr("union")
    if operation == _SET_UNION + 1:
        return cstr("intersection")
    if operation == _SET_UNION + 2:
        return cstr("difference")
    if operation == _SET_UNION + 3:
        return cstr("update")
    if operation == _SET_UNION + 4:
        return cstr("intersection_update")
    if operation == _SET_UNION + 5:
        return cstr("difference_update")
    if operation == _SET_UNION + 6:
        return cstr("symmetric_difference")
    if operation == _SET_UNION + 7:
        return cstr("symmetric_difference_update")
    return null()


def _note_operation(namespace, number: int, name) -> int:
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return -1
    member = py_dict_get(namespace, key)
    py_decref(key)
    if ptr_is_null(member) != 0:
        # A set has no __getitem__, a frozenset nothing that changes it.
        return -1 if py_err_occurred() != 0 else 0
    _note_number(member, number)
    py_decref(member)
    return 0


@c_abi_export("pcc_inherited_initializer_note")
def pcc_inherited_initializer_note(namespace, tag: int) -> int:
    """Note the ``__init__``, if there is one, in the native ``namespace`` of
    the builtin exception class with ``tag``. 0, or -1 with the exception."""
    return _note_operation(namespace, _OF_EXCEPTION + tag, cstr("__init__"))


@c_abi_export("pcc_inherited_members_note")
def pcc_inherited_members_note(namespace, tag: int) -> int:
    """Note the members in the native ``namespace`` of list, dict, set or
    frozenset, before it is published. 0, or -1 with the exception."""
    operation: int = 1
    while operation < _OWNER_BLOCK:
        if operation < _FIRST_OWN:
            name = _container_operation_name(operation)
        elif tag == PY_TYPE_LIST:
            name = _list_operation_name(operation)
        elif tag == PY_TYPE_DICT:
            name = _dict_operation_name(operation)
        else:
            name = _set_operation_name(operation)
        if ptr_is_null(name) != 0:
            return _note_operation(namespace, _owner_block(tag) + _INIT, cstr("__init__"))
        if _note_operation(namespace, _owner_block(tag) + operation, name) != 0:
            return -1
        operation = operation + 1
    return 0


# ---- Calls -------------------------------------------------------------------
# Each answers 0 with the NEW result in the empty root ``result_slot``, -1 with
# the exception, or 1 when it has done nothing.


def _answer(result, result_slot) -> int:
    """``result``, NEW; NULL when the kernel raised."""
    if py_err_occurred() != 0:
        py_decref(result)
        return -1
    if ptr_is_null(result) != 0:
        py_runtime_error_if_unset(cstr("inherited member"), cstr("a builtin method returned NULL without an exception"))
        return -1
    store_ptr(result_slot, 0, result)
    return pcc_gc_publish_owned_root(result_slot)


def _answer_none(result_slot) -> int:
    if py_err_occurred() != 0:
        return -1
    none = global_load_ptr("py_None")
    py_incref(none)
    store_ptr(result_slot, 0, none)
    return pcc_gc_publish_owned_root(result_slot)


def _answer_count(count: int, result_slot) -> int:
    if py_err_occurred() != 0:
        return -1
    return _answer(py_int_from_i64(count), result_slot)


def _answer_truth(truth: int, result_slot) -> int:
    if py_err_occurred() != 0:
        return -1
    return _answer(py_bool_from_bit(1 if truth != 0 else 0), result_slot)


def _list_call(operation: int, receiver, items, count: int, first, second, result_slot) -> int:
    if count == 1:
        if operation == _LIST_APPEND:
            py_list_append(items, first)
            return _answer_none(result_slot)
        if operation == _GETITEM:
            return _answer(py_obj_subscript(items, first), result_slot)
        if operation == _POP:
            if is_tagged_int(first) == 0:
                return 1
            return _answer(py_list_pop(items, untag_int(first)), result_slot)
        if operation == _LIST_EXTEND:
            if ptr_eq(first, receiver) != 0:
                # The list itself twice: its length is read once.
                first = items
            py_list_extend(items, first)
            return _answer_none(result_slot)
        if operation == _CONTAINS:
            return _answer_truth(py_obj_contains(items, first), result_slot)
        if operation == _LIST_REMOVE:
            py_list_remove(items, first)
            return _answer_none(result_slot)
        if operation == _LIST_INDEX:
            return _answer_count(py_list_index_range(items, first, 0, 9223372036854775807), result_slot)
        if operation == _LIST_COUNT:
            return _answer_count(py_list_count(items, first), result_slot)
        if operation == _DELITEM:
            if py_obj_delete_subscript(items, first) != 0:
                return -1
            return _answer_none(result_slot)
        return 1
    if count == 0:
        if operation == _POP:
            return _answer(py_list_pop(items, -1), result_slot)
        if operation == _LEN:
            return _answer_count(py_list_len(items), result_slot)
        if operation == _ITER:
            return _answer(py_obj_iter(items), result_slot)
        if operation == _CLEAR:
            py_list_clear(items)
            return _answer_none(result_slot)
        if operation == _COPY:
            return _answer(py_list_copy(items), result_slot)
        if operation == _LIST_REVERSE:
            py_list_reverse(items)
            return _answer_none(result_slot)
        if operation == _LIST_SORT:
            return _answer(py_list_sort_call(items, null(), null()), result_slot)
        return 1
    if operation == _SETITEM:
        if py_obj_assign_subscript(items, first, second) != 0:
            return -1
        return _answer_none(result_slot)
    if operation == _LIST_INSERT and is_tagged_int(first) != 0:
        py_list_insert(items, untag_int(first), second)
        return _answer_none(result_slot)
    return 1


def _dict_call(operation: int, receiver, value_slot, sources, count: int, first, second, result_slot) -> int:
    table = load_ptr(value_slot, 0)
    if (operation == _DICT_GET or operation == _DICT_SETDEFAULT) and count != 0:
        absent = global_addr("py_None")
        if count == 2:
            absent = load_ptr(sources, C_POINTER_SIZE)
        status: int = 0
        if operation == _DICT_GET:
            status = py_dict_get_default_slots(value_slot, load_ptr(sources, 0), absent, result_slot)
        else:
            status = py_dict_setdefault_slots(value_slot, load_ptr(sources, 0), absent, result_slot)
        if status != 0:
            return -1
        return pcc_gc_publish_owned_root(result_slot)
    if operation == _POP and count != 0:
        taken = py_dict_take(table, first)
        if ptr_is_null(taken) != 0 and py_err_occurred() == 0:
            if count == 1:
                py_raise_owned(py_exc_new_with_value(4, first))  # KeyError(key)
                return -1
            py_incref(second)
            taken = second
        return _answer(taken, result_slot)
    if count == 1:
        if operation == _GETITEM:
            if ptr_eq(table, receiver) != 0:
                return _answer(py_dict_getitem(table, first), result_slot)
            # The class may have __missing__.
            return _answer(py_dict_subclass_getitem(receiver, first), result_slot)
        if operation == _CONTAINS:
            return _answer_truth(py_dict_contains(table, first), result_slot)
        if operation == _DELITEM:
            if py_dict_del(table, first) < 0 and py_err_occurred() == 0:
                py_raise_owned(py_exc_new_with_value(4, first))  # KeyError(key)
            return _answer_none(result_slot)
        if operation == _DICT_UPDATE and _tag_of(first) == PY_TYPE_DICT:
            py_dict_update(table, first)
            return _answer_none(result_slot)
        return 1
    if count == 0:
        if operation == _DICT_ITEMS:
            return _answer(py_dict_view_new(table, 2), result_slot)
        if operation == _DICT_VALUES:
            return _answer(py_dict_view_new(table, 1), result_slot)
        if operation == _DICT_KEYS:
            return _answer(py_dict_view_new(table, 0), result_slot)
        if operation == _LEN:
            return _answer_count(py_dict_len(table), result_slot)
        if operation == _ITER:
            return _answer(py_obj_iter(table), result_slot)
        if operation == _DICT_POPITEM and py_dict_len(table) != 0:
            return _answer(py_dict_popitem(table), result_slot)
        if operation == _CLEAR:
            py_dict_clear(table)
            return _answer_none(result_slot)
        if operation == _COPY:
            return _answer(pcc_dict_copy_of_receiver(receiver, table), result_slot)
        return 1
    if operation == _SETITEM:
        py_dict_set(table, first, second)
        return _answer_none(result_slot)
    return 1


def _set_algebra(method: int, keys, first, result_slot) -> int:
    """union and its kin with one operand, as the member gives it to them."""
    inputs = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(inputs, 0, keys)
    store_ptr(inputs, C_POINTER_SIZE, null())
    store_ptr(inputs, 2 * C_POINTER_SIZE, null())
    pcc_gc_frame_enter(global_addr("pcc_inherited_member_inputs_map"), inputs)
    operands = py_tuple_new(1)
    status: int = -1
    if ptr_is_null(operands) == 0:
        store_ptr(inputs, C_POINTER_SIZE, operands)
        py_tuple_set_item(operands, 0, first)
        status = py_set_call_method_slots(
            inputs, method, ptr_add(inputs, C_POINTER_SIZE), ptr_add(inputs, 2 * C_POINTER_SIZE), result_slot)
    pcc_gc_frame_leave(inputs)
    py_decref(operands)
    return status


def _set_call(operation: int, keys, count: int, first, result_slot) -> int:
    if count == 1:
        if operation == _SET_ADD:
            py_set_add(keys, first)
            return _answer_none(result_slot)
        if operation == _CONTAINS:
            return _answer_truth(py_obj_contains(keys, first), result_slot)
        if operation == _SET_DISCARD:
            py_set_remove(keys, first)
            return _answer_none(result_slot)
        if operation == _SET_REMOVE:
            py_set_remove_key(keys, first)
            return _answer_none(result_slot)
        if operation == _SET_ISSUBSET:
            return _answer_truth(py_set_issubset(keys, first), result_slot)
        if operation == _SET_ISSUPERSET:
            return _answer_truth(py_set_issuperset(keys, first), result_slot)
        if operation == _SET_ISDISJOINT:
            return _answer_truth(py_set_isdisjoint(keys, first), result_slot)
        if operation >= _SET_UNION and operation <= _SET_LAST:
            return _set_algebra(operation - _SET_UNION, keys, first, result_slot)
        return 1
    if count == 0:
        if operation == _POP:
            return _answer(py_set_pop(keys), result_slot)
        if operation == _LEN:
            return _answer_count(py_set_len(keys), result_slot)
        if operation == _ITER:
            return _answer(py_obj_iter(keys), result_slot)
        if operation == _CLEAR:
            py_set_clear(keys)
            return _answer_none(result_slot)
        if operation == _COPY:
            if py_set_is_frozen(keys) != 0:
                py_incref(keys)
                return _answer(keys, result_slot)
            return _answer(py_set_from_iterable(keys), result_slot)
    return 1


def _tuple_call(operation: int, receiver, items, count: int, first, result_slot) -> int:
    if count == 1:
        if operation == _TUPLE_GETITEM:
            if is_tagged_int(first) == 0:
                return 1
            return _answer(py_tuple_getitem(items, untag_int(first)), result_slot)
        if operation == _TUPLE_CONTAINS:
            return _answer_truth(py_obj_contains(items, first), result_slot)
        if operation == _TUPLE_COUNT:
            return _answer_count(py_tuple_count(items, first), result_slot)
        if operation == _TUPLE_INDEX:
            return _answer_count(py_tuple_index_range(items, first, null(), null()), result_slot)
        return 1
    if count == 0:
        if operation == _TUPLE_LEN:
            return _answer_count(py_tuple_len(items), result_slot)
        if operation == _TUPLE_ITER:
            return _answer(py_tuple_iter_new(receiver), result_slot)
    return 1


def _str_call(operation: int, text, count: int, first, second, result_slot) -> int:
    if count == 0:
        if operation == _STR_LEN:
            return _answer_count(py_str_len(text), result_slot)
        return 1
    answered = stack_alloc(8)
    result = pcc_str_member_direct(operation, text, first, second, answered)
    if load_i64(answered, 0) == 0:
        return 1
    return _answer(result, result_slot)


def _tag_of(value) -> int:
    """The type tag of an object in memory, else 0, which no type has."""
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return 0
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _kept_value_slot(receiver_slot, tag: int):
    """The slot of the value with ``tag`` that a member acts on: the
    receiver's own, for an exact list, dict, ..., or that of the value its
    instance keeps. NULL for any other receiver, and before the first use."""
    receiver = load_ptr(receiver_slot, 0)
    kind: int = _tag_of(receiver)
    if kind == tag:
        return receiver_slot
    if kind != PY_TYPE_INSTANCE and (kind < PY_TYPE_USER_CLASS_START or kind >= PY_TYPE_CEXT_TAG_BASE):
        return null()
    cls = pcc_gc_load_ptr(receiver, ptr_add(receiver, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    slot = pcc_class_instance_builtin_payload_slot(receiver, cls)
    if ptr_is_null(slot) != 0 or _tag_of(pcc_gc_load_ptr(receiver, slot)) != tag:
        return null()
    return slot


def _init_call(number: int, receiver, argument, keywords, result_slot) -> int:
    """The ``__init__`` of list, dict or set, which has ``number``, with the
    slot of one argument or NULL, and NULL or the dict of the keywords that
    only dict takes. An instance without a value gets it now."""
    if number < _OF_DICT:
        tag: int = PY_TYPE_LIST
        value = py_list_payload(receiver)
    elif number < _OF_SET:
        tag = PY_TYPE_DICT
        value = py_dict_payload(receiver)
    else:
        tag = PY_TYPE_SET
        value = py_set_payload(receiver)
        if ptr_is_null(value) == 0 and py_set_is_frozen(value) != 0:
            return 1
    if ptr_is_null(value) != 0:
        return -1 if py_err_occurred() != 0 else 1
    if pcc_container_subclass_init(tag, receiver, value, argument, null(), 0, keywords) != 0:
        return -1
    return _answer_none(result_slot)


# More arguments take the ordinary call.
_EXCEPTION_VALUES = 8


def _exception_init_call(family: int, receiver, values, count: int, args, keywords, result_slot) -> int:
    """The ``__init__`` of the builtin exception class with the tag
    ``family``, with the ``count`` arguments at ``values``. ``args`` is their
    tuple, which the exception then keeps, or NULL, and ``keywords`` a dict
    that is not empty or NULL. pcc/proof/exception_init.py."""
    if count > _EXCEPTION_VALUES or ptr_is_null(py_exc_state(receiver)) != 0:
        return 1
    if family == 0:
        if ptr_is_null(keywords) == 0:
            return 1
        if count < 2:
            if pcc_exception_keep(receiver, load_ptr(values, 0) if count != 0 else null(), 0) != 0:
                return 1
            return _answer_none(result_slot)
    elif py_exc_member_family(receiver) != family:
        return 1
    made = null()
    if ptr_is_null(args) != 0:
        made = py_tuple_new(0) if count == 0 else py_tuple_of_values(values, count, 0)
        if ptr_is_null(made) != 0:
            return -1
        args = made
    if family == 0:
        status: int = pcc_exception_keep(receiver, args, 1)
    else:
        status = py_exc_init(receiver, family, args, keywords)
    if ptr_is_null(made) == 0:
        py_decref(made)
    if status != 0:
        return status
    return _answer_none(result_slot)


def _exception_init_given(family: int, receiver, args, keywords, result_slot) -> int:
    """_exception_init_call with the operands of pcc_inherited_init_call."""
    count: int = 0
    values = null()
    if ptr_is_null(args) == 0:
        count = py_tuple_len(args)
        values = ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET)
    if ptr_is_null(receiver) != 0:
        if count == 0:
            return 1
        receiver = load_ptr(values, 0)
        values = ptr_add(values, C_POINTER_SIZE)
        count = count - 1
        args = null()
    if _tag_of(keywords) != PY_TYPE_DICT or py_dict_len(keywords) == 0:
        keywords = null()
    return _exception_init_call(family, receiver, values, count, args, keywords, result_slot)


def _exception_init_roots(family: int, receiver, sources, count: int, result_slot) -> int:
    """_exception_init_call with the roots of the arguments."""
    if count > _EXCEPTION_VALUES:
        return 1
    values = stack_alloc(_EXCEPTION_VALUES * C_POINTER_SIZE)
    index: int = 0
    while index < count:
        value = load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)
        if ptr_is_null(value) != 0:
            return 1
        store_ptr(values, index * C_POINTER_SIZE, value)
        index = index + 1
    return _exception_init_call(family, receiver, values, count, null(), null(), result_slot)


@c_abi_export("pcc_inherited_init_call")
def pcc_inherited_init_call(method, receiver, args, keywords, result_slot) -> int:
    """``method(receiver, *args, **keywords)`` when ``method`` is the
    ``__init__`` of list, dict, set or a builtin exception class, with the
    answers of the calls above.

    ``args`` is a tuple or NULL, and has the receiver too when ``receiver``
    is NULL. ``keywords`` is a dict, None or NULL. The caller owns them all.
    """
    if _tag_of(method) != PY_TYPE_FUNC:
        return 1
    descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
    if ptr_is_null(descriptor) != 0 or load_i64(descriptor, _DESCRIPTOR_FORMALS) != _MEMBER_FORMALS:
        return 1
    number: int = load_i64(descriptor, _DESCRIPTOR_OPERATION)
    if number >= _OF_EXCEPTION:
        return _exception_init_given(number - _OF_EXCEPTION, receiver, args, keywords, result_slot)
    if number >= _OF_FROZENSET or number % _OWNER_BLOCK != _INIT:
        return 1
    count: int = 0
    items = null()
    if ptr_is_null(args) == 0:
        count = py_tuple_len(args)
        items = ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET)
    if ptr_is_null(receiver) != 0:
        if count == 0:
            return 1
        receiver = load_ptr(items, 0)
        items = ptr_add(items, C_POINTER_SIZE)
        count = count - 1
    if count > 1:
        return 1
    if _tag_of(keywords) != PY_TYPE_DICT or py_dict_len(keywords) == 0:
        keywords = null()
    elif number < _OF_DICT or number >= _OF_SET:
        return 1
    return _init_call(number, receiver, items if count != 0 else null(), keywords, result_slot)


def _pair_of_bound_method(method):
    """The items of the pair of a function and its receiver that a method
    bound to an instance holds (borrowed), or NULL."""
    if pcc_is_instance_bound_method(method) == 0:
        return null()
    captures = pcc_gc_load_ptr(method, ptr_add(method, _FUNC_CAPTURES_OFFSET))
    if _tag_of(captures) != PY_TYPE_TUPLE or load_i64(captures, PYTUPLEOBJECT_LEN_OFFSET) != 2:
        return null()
    pair = load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET)
    if _tag_of(pair) != PY_TYPE_TUPLE or load_i64(pair, PYTUPLEOBJECT_LEN_OFFSET) != 2:
        return null()
    items = ptr_add(pair, PYTUPLEOBJECT_ITEMS_OFFSET)
    # The pair may hold the address of a C function instead.
    if is_tagged_int(load_ptr(items, 0)) != 0 or pcc_gc_pointer_is_managed(load_ptr(items, 0)) == 0:
        return null()
    return items


@c_abi_export("pcc_inherited_member_call_roots")
def pcc_inherited_member_call_roots(method, receiver_slot, sources, count: i64, result_slot) -> i64:
    """Call ``method``, a member of a builtin type, on the value that its
    receiver is or keeps, with the roots of its ``count`` arguments.

    The receiver is in ``receiver_slot``. With NULL it is the first of the
    arguments, as in ``list.append(items, x)``, or the one that ``method`` is
    bound to. 0 with the NEW result in the empty root ``result_slot``, or -1
    with an exception. 1 for any other callable, receiver or arguments, which
    take the ordinary call: nothing has happened. The caller's roots hold the
    method, the receiver, and with it the kept value, and the arguments.
    """
    if _tag_of(method) != PY_TYPE_FUNC:
        return 1
    given: int = int(count)
    descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
    if ptr_is_null(descriptor) != 0:
        if ptr_is_null(receiver_slot) == 0:
            return 1
        pair = _pair_of_bound_method(method)
        if ptr_is_null(pair) != 0 or _tag_of(load_ptr(pair, 0)) != PY_TYPE_FUNC:
            return 1
        method = load_ptr(pair, 0)
        receiver_slot = ptr_add(pair, C_POINTER_SIZE)
        descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)
        if ptr_is_null(descriptor) != 0:
            return 1
    if load_i64(descriptor, _DESCRIPTOR_FORMALS) != _MEMBER_FORMALS:
        return 1
    if ptr_is_null(receiver_slot) != 0:
        if given < 1:
            return 1
        receiver_slot = load_ptr(sources, 0)
        sources = ptr_add(sources, C_POINTER_SIZE)
        given = given - 1
    if (ptr_is_null(load_ptr(method, _FUNC_SELF_OFFSET)) == 0
            or (load_i32(method, PYOBJECTHEADER_FLAGS_OFFSET)
                & (PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0):
        return 1
    number: int = load_i64(descriptor, _DESCRIPTOR_OPERATION)
    if number >= _OF_EXCEPTION:
        return i64(_exception_init_roots(number - _OF_EXCEPTION, load_ptr(receiver_slot, 0), sources, given, result_slot))
    if given > 2:
        return 1
    first = null()
    second = null()
    if given > 0:
        first = load_ptr(load_ptr(sources, 0), 0)
        if ptr_is_null(first) != 0:
            return 1
    if given > 1:
        second = load_ptr(load_ptr(sources, C_POINTER_SIZE), 0)
        if ptr_is_null(second) != 0:
            return 1
    if number < _OF_FROZENSET and number % _OWNER_BLOCK == _INIT:
        if given > 1:
            return 1
        return i64(_init_call(number, load_ptr(receiver_slot, 0),
                              load_ptr(sources, 0) if given != 0 else null(), null(), result_slot))
    if number < _OF_DICT:
        slot = _kept_value_slot(receiver_slot, PY_TYPE_LIST)
        if ptr_is_null(slot) != 0:
            return 1
        return i64(_list_call(number - _OF_LIST, load_ptr(receiver_slot, 0), load_ptr(slot, 0),
                              given, first, second, result_slot))
    if number < _OF_SET:
        slot = _kept_value_slot(receiver_slot, PY_TYPE_DICT)
        if ptr_is_null(slot) != 0:
            return 1
        return i64(_dict_call(number - _OF_DICT, load_ptr(receiver_slot, 0), slot, sources,
                              given, first, second, result_slot))
    if number < _OF_TUPLE:
        slot = _kept_value_slot(receiver_slot, PY_TYPE_SET)
        if ptr_is_null(slot) != 0:
            return 1
        frozen: int = 1 if number >= _OF_FROZENSET else 0
        if py_set_is_frozen(load_ptr(slot, 0)) != frozen:
            return 1
        return i64(_set_call(number - (_OF_FROZENSET if frozen != 0 else _OF_SET), load_ptr(slot, 0),
                             given, first, result_slot))
    if number < _OF_STR:
        slot = _kept_value_slot(receiver_slot, PY_TYPE_TUPLE)
        if ptr_is_null(slot) != 0:
            return 1
        return i64(_tuple_call(number - _OF_TUPLE, load_ptr(receiver_slot, 0), load_ptr(slot, 0),
                               given, first, result_slot))
    slot = _kept_value_slot(receiver_slot, PY_TYPE_STR)
    if ptr_is_null(slot) != 0:
        return 1
    return i64(_str_call(number - _OF_STR, load_ptr(slot, 0), given, first, second, result_slot))
