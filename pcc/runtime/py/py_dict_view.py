"""dict_keys, dict_values and dict_items: the live views of a dict.

``d.keys()``, ``d.values()`` and ``d.items()`` give an instance of one of
three immortal builtin classes whose only field is the dict. Every member
reads the dict when it is called, so a view follows later changes. len(), in,
iter(), reversed(), repr(), the comparisons and the set operators reach the
members through the ordinary special-method lookup, as they do range's.

A dict subclass instance's view holds the dict that stores its items.
``mapping`` answers a mappingproxy, a read-only instance over the same dict;
types.MappingProxyType makes one over any mapping.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_IMMORTAL, PY_TYPE_DICT, PY_TYPE_INSTANCE, PY_TYPE_LIST, PY_TYPE_SET,
    PY_TYPE_TUPLE, PY_TYPE_USER_CLASS_START, PYINSTANCEOBJECT_CLS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i64, cstr, define_global_null_ptr_array, global_addr,
    global_load_ptr, int_to_ptr, is_tagged_int, load_i32, load_ptr, null, ptr_add, ptr_eq,
    ptr_is_null, ptr_to_int, stack_alloc, store_ptr, strlen,
)

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_args = extern("pcc_class_object_call_args", (c_ptr, c_ptr), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_class_add_method = extern("py_class_add_method", (c_ptr, c_ptr, c_ptr), c_void)
py_class_mark_slots_only = extern("py_class_mark_slots_only", (c_ptr,), c_void)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_entries_iter = extern("py_dict_entries_iter", (c_ptr, c_int64), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_getitem = extern("py_dict_getitem", (c_ptr, c_ptr), c_ptr)
py_class_mark_pattern_kind = extern("py_class_mark_pattern_kind", (c_ptr, c_int64), c_void)
py_dict_items = extern("py_dict_items", (c_ptr,), c_ptr)
py_dict_keys = extern("py_dict_keys", (c_ptr,), c_ptr)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_values = extern("py_dict_values", (c_ptr,), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_get_field = extern("py_instance_get_field", (c_ptr, c_int32), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_set_field = extern("py_instance_set_field", (c_ptr, c_int32, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_iter_adapter_call = extern("py_iter_adapter_call", (c_int64, c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_contains = extern("py_obj_contains", (c_ptr, c_ptr), c_int64)
py_obj_eq_value = extern("py_obj_eq_value", (c_ptr, c_ptr), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_obj_iter = extern("py_obj_iter", (c_ptr,), c_ptr)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_obj_or = extern("py_obj_or", (c_ptr, c_ptr), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_richcompare = extern("py_obj_richcompare", (c_ptr, c_ptr, c_int64), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_property_new = extern("py_property_new", (c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_repr_enter = extern("py_repr_enter", (c_ptr, c_ptr), c_int64)
py_repr_leave = extern("py_repr_leave", (c_ptr,), c_void)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_void)
py_set_add = extern("py_set_add", (c_ptr, c_ptr), c_void)
py_set_difference_update = extern("py_set_difference_update", (c_ptr, c_ptr), c_void)
py_set_from_iterable = extern("py_set_from_iterable", (c_ptr,), c_ptr)
py_set_new = extern("py_set_new", (), c_ptr)
py_set_payload = extern("py_set_payload", (c_ptr,), c_ptr)
py_set_symmetric_difference_update = extern(
    "py_set_symmetric_difference_update", (c_ptr, c_ptr), c_void)
py_set_update = extern("py_set_update", (c_ptr, c_ptr), c_void)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_type_builtin = extern("py_type_builtin", (c_ptr,), c_ptr)
py_typed_loop_next = extern("py_typed_loop_next", (c_ptr,), c_ptr)

_KEYS = 0
_VALUES = 1
_ITEMS = 2
_PROXY = 3
_CLASSES = 4

define_global_null_ptr_array("pcc_dict_view_classes", 4)

# py_dict_entries_iter's modes.
_WALK_VALUES = 0
_WALK_ITEMS = 1
_WALK_REVERSED = 2
_WALK_KEYS = 4

_REVERSED_BUILTIN = 4  # py_iter_adapter_call's kind of reversed()

_VIEW_LEN = 0
_VIEW_ITER = 1
_VIEW_REVERSED = 2
_VIEW_REPR = 3
_VIEW_MAPPING = 4
_VIEW_CONTAINS = 5
_VIEW_ISDISJOINT = 6
_VIEW_EQ = 7
_VIEW_NE = 8
_VIEW_LT = 9
_VIEW_LE = 10
_VIEW_GT = 11
_VIEW_GE = 12
_VIEW_AND = 13
_VIEW_RAND = 14
_VIEW_OR = 15
_VIEW_ROR = 16
_VIEW_SUB = 17
_VIEW_RSUB = 18
_VIEW_XOR = 19
_VIEW_RXOR = 20
_VIEW_MEMBERS = 21

_PROXY_LEN = 0
_PROXY_ITER = 1
_PROXY_REVERSED = 2
_PROXY_REPR = 3
_PROXY_STR = 4
_PROXY_GETITEM = 5
_PROXY_CONTAINS = 6
_PROXY_EQ = 7
_PROXY_NE = 8
_PROXY_OR = 9
_PROXY_ROR = 10
_PROXY_GET = 11
_PROXY_KEYS = 12
_PROXY_VALUES = 13
_PROXY_ITEMS = 14
_PROXY_COPY = 15
_PROXY_HASH = 16
_PROXY_IOR = 17
_PROXY_NEW = 18
_PROXY_MEMBERS = 19

# py_obj_richcompare's operations.
_OP_LT = 0
_OP_LE = 1
_OP_EQ = 2
_OP_NE = 3
_OP_GT = 4
_OP_GE = 5


def _class_name(kind: int):
    if kind == _KEYS:
        return cstr("dict_keys")
    if kind == _VALUES:
        return cstr("dict_values")
    if kind == _ITEMS:
        return cstr("dict_items")
    return cstr("mappingproxy")


def _instance_kind(o) -> int:
    """Which of this module's classes ``o`` is an instance of, or -1."""
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return -1
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return -1
    cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0 or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL) == 0:
        return -1
    classes = global_addr("pcc_dict_view_classes")
    address: int = ptr_to_int(cls)
    kind: int = 0
    while kind < _CLASSES:
        if atomic_load_i64(classes, kind * 8, "acquire") == address:
            return kind
        kind = kind + 1
    return -1


@c_abi_export("py_dict_view_class_kind")
def py_dict_view_class_kind(cls) -> int:
    """0, 1 or 2 when ``cls`` is dict_keys, dict_values or dict_items, else -1."""
    classes = global_addr("pcc_dict_view_classes")
    kind: int = 0
    while kind < _PROXY:
        address: int = atomic_load_i64(classes, kind * 8, "acquire")
        if address != 0 and ptr_eq(int_to_ptr(address), cls) != 0:
            return kind
        kind = kind + 1
    return -1


@c_abi_export("py_dict_view_kind")
def py_dict_view_kind(o) -> int:
    """0 for a dict_keys, 1 for a dict_values, 2 for a dict_items, else -1."""
    kind: int = _instance_kind(o)
    return -1 if kind == _PROXY else kind


@c_abi_export("py_dict_view_new")
def py_dict_view_new(mapping, kind: int):
    """A NEW view of the exact dict ``mapping``."""
    cls = _class(kind)
    if ptr_is_null(cls) != 0:
        return null()
    view = py_instance_new(cls)
    if ptr_is_null(view) == 0:
        py_instance_set_field(view, 0, mapping)
    return view


@c_abi_export("py_mappingproxy_type")
def py_mappingproxy_type():
    """types.MappingProxyType, BORROWED."""
    return _class(_PROXY)


@c_abi_export("py_mappingproxy_new")
def py_mappingproxy_new(mapping):
    """A NEW read-only view of ``mapping``."""
    return py_dict_view_new(mapping, _PROXY)


@c_abi_export("py_dict_view_len")
def py_dict_view_len(view) -> int:
    mapping = py_instance_get_field(view, 0)
    if ptr_is_null(mapping) != 0:
        return 0
    length: int = py_dict_len(mapping)
    py_decref(mapping)
    return length


@c_abi_export("py_dict_walk")
def py_dict_walk(mapping, kind: int):
    """A NEW iterator over an exact dict's keys, values or items, as
    ``iter()`` of the view gives."""
    if kind == _KEYS:
        return py_dict_entries_iter(mapping, _WALK_KEYS)
    return py_dict_entries_iter(mapping, _WALK_ITEMS if kind == _ITEMS else _WALK_VALUES)


@c_abi_export("py_dict_view_iter")
def py_dict_view_iter(view, kind: int):
    mapping = py_instance_get_field(view, 0)
    if ptr_is_null(mapping) != 0:
        return null()
    result = py_dict_walk(mapping, kind)
    py_decref(mapping)
    return result


@c_abi_export("py_dict_view_list")
def py_dict_view_list(o):
    """NEW list of what a dict view gives now; NULL without an exception
    when ``o`` is no dict view."""
    kind: int = py_dict_view_kind(o)
    if kind < 0:
        return null()
    mapping = py_instance_get_field(o, 0)
    if ptr_is_null(mapping) != 0:
        return null()
    result = null()
    if kind == _KEYS:
        result = py_dict_keys(mapping)
    elif kind == _VALUES:
        result = py_dict_values(mapping)
    else:
        result = py_dict_items(mapping)
    py_decref(mapping)
    return result


@c_abi_export("py_dict_view_contains")
def py_dict_view_contains(view, kind: int, item) -> int:
    """``item in view``: 1 or 0, 0 also with an exception set."""
    if kind == _VALUES:
        return _iterates_to(view, item)
    mapping = py_instance_get_field(view, 0)
    if ptr_is_null(mapping) != 0:
        return 0
    found: int = 0
    if kind == _KEYS:
        found = py_obj_contains(mapping, item)
    elif _is_pair(item) != 0:
        key = py_tuple_get(item, 0)
        held = py_dict_get(mapping, key)
        py_decref(key)
        if ptr_is_null(held) == 0:
            value = py_tuple_get(item, 1)
            found = _same(held, value)
            py_decref(value)
            py_decref(held)
    py_decref(mapping)
    return found if py_err_occurred() == 0 else 0


def _is_pair(item) -> int:
    if ptr_is_null(item) != 0 or is_tagged_int(item) != 0:
        return 0
    if load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        return 0
    return 1 if py_tuple_len(item) == 2 else 0


def _same(left, right) -> int:
    """Containers compare by identity first, then by ==."""
    if ptr_eq(left, right) != 0:
        return 1
    return py_obj_eq_value(left, right)


def _iterates_to(iterable, item) -> int:
    walk = py_obj_iter(iterable)
    if ptr_is_null(walk) != 0:
        return 0
    found: int = 0
    done: int = 0
    while done == 0:
        value = py_typed_loop_next(walk)
        if ptr_is_null(value) != 0:
            done = 1
        else:
            found = _same(value, item)
            py_decref(value)
            if found != 0 or py_err_occurred() != 0:
                done = 1
    py_decref(walk)
    return found


def _is_set_like(o) -> int:
    """Whether a keys or items view compares with ``o``: a set, a frozenset,
    or another such view."""
    kind: int = py_dict_view_kind(o)
    if kind >= 0:
        return 1 if kind != _VALUES else 0
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    if load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_SET:
        return 1
    return 1 if ptr_is_null(py_set_payload(o)) == 0 else 0


def _all_in(source, container) -> int:
    """Whether every item of ``source`` is in ``container``."""
    walk = py_obj_iter(source)
    if ptr_is_null(walk) != 0:
        return 0
    answer: int = 1
    done: int = 0
    while done == 0:
        item = py_typed_loop_next(walk)
        if ptr_is_null(item) != 0:
            done = 1
        else:
            if py_obj_contains(container, item) == 0:
                answer = 0
                done = 1
            py_decref(item)
    py_decref(walk)
    return answer if py_err_occurred() == 0 else 0


def _compared(view, other, op: int):
    """``view <op> other`` as CPython's dictview_richcompare answers it."""
    if _is_set_like(other) == 0:
        return _borrowed(global_load_ptr("py_NotImplemented"))
    mine: int = py_dict_view_len(view)
    theirs: int = py_obj_len(other)
    if py_err_occurred() != 0:
        return null()
    answer: int = 0
    if op == _OP_EQ or op == _OP_NE:
        if mine == theirs:
            answer = _all_in(view, other)
        if op == _OP_NE:
            answer = 1 - answer
    elif op == _OP_LT or op == _OP_LE:
        if mine < theirs or (op == _OP_LE and mine == theirs):
            answer = _all_in(view, other)
    elif mine > theirs or (op == _OP_GE and mine == theirs):
        answer = _all_in(other, view)
    if py_err_occurred() != 0:
        return null()
    return _truth(answer)


def _borrowed(value):
    py_incref(value)
    return value


def _truth(value: int):
    if value != 0:
        return _borrowed(global_load_ptr("py_True"))
    return _borrowed(global_load_ptr("py_False"))


def _intersection(view, other):
    """A NEW set of the items of both, walking the smaller of two views."""
    source = other
    container = view
    if py_dict_view_kind(other) >= 0 and _is_set_like(other) != 0:
        if py_dict_view_len(other) > py_dict_view_len(view):
            source = view
            container = other
    result = py_set_new()
    walk = py_obj_iter(source)
    if ptr_is_null(walk) != 0 or ptr_is_null(result) != 0:
        return _finished(result, walk)
    done: int = 0
    while done == 0:
        item = py_typed_loop_next(walk)
        if ptr_is_null(item) != 0:
            done = 1
        else:
            if py_obj_contains(container, item) != 0:
                py_set_add(result, item)
            py_decref(item)
            if py_err_occurred() != 0:
                done = 1
    return _finished(result, walk)


def _finished(result, walk):
    """``result``, or NULL when an exception is set; releases ``walk``."""
    if ptr_is_null(walk) == 0:
        py_decref(walk)
    if ptr_is_null(result) == 0 and py_err_occurred() != 0:
        py_decref(result)
        return null()
    return result


def _combined(left, right, member: int):
    """A NEW set: ``left`` | - or ^ ``right``, each any iterable."""
    result = py_set_from_iterable(left)
    if ptr_is_null(result) != 0 or py_err_occurred() != 0:
        return _finished(result, null())
    if member == _VIEW_OR:
        py_set_update(result, right)
    elif member == _VIEW_SUB:
        py_set_difference_update(result, right)
    else:
        py_set_symmetric_difference_update(result, right)
    return _finished(result, null())


def _disjoint(view, other):
    if ptr_eq(view, other) != 0:
        return _truth(1 if py_dict_view_len(view) == 0 else 0)
    source = other
    container = view
    if _is_set_like(other) != 0 and py_obj_len(other) > py_dict_view_len(view):
        source = view
        container = other
    walk = py_obj_iter(source)
    if ptr_is_null(walk) != 0:
        return null()
    shared: int = 0
    done: int = 0
    while done == 0:
        item = py_typed_loop_next(walk)
        if ptr_is_null(item) != 0:
            done = 1
        else:
            shared = py_obj_contains(container, item)
            py_decref(item)
            if shared != 0 or py_err_occurred() != 0:
                done = 1
    py_decref(walk)
    if py_err_occurred() != 0:
        return null()
    return _truth(1 - shared)


def _wrapped_repr(owner, shown):
    """``owner(shown)`` as a NEW str, taking over ``shown``."""
    if ptr_is_null(shown) != 0:
        return null()
    result = _joined(py_str_new(owner, strlen(owner)), py_str_new(cstr("("), 1))
    return _joined(_joined(result, shown), py_str_new(cstr(")"), 1))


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


def _view_repr(view, kind: int):
    record = stack_alloc(16)
    if py_repr_enter(record, view) == 0:
        return py_str_new(cstr("..."), 3)
    shown = null()
    items = py_dict_view_list(view)
    if ptr_is_null(items) == 0:
        shown = py_obj_repr(items)
        py_decref(items)
    py_repr_leave(record)
    return _wrapped_repr(_class_name(kind), shown)


def _reversed(mapping, kind: int):
    if kind == _VALUES:
        return py_dict_entries_iter(mapping, _WALK_VALUES + _WALK_REVERSED)
    if kind == _ITEMS:
        return py_dict_entries_iter(mapping, _WALK_ITEMS + _WALK_REVERSED)
    return _reversed_mapping(mapping)


def _reversed_mapping(mapping):
    args = py_tuple_new(1)
    if ptr_is_null(args) != 0:
        return null()
    py_tuple_set_item(args, 0, mapping)
    result = py_iter_adapter_call(_REVERSED_BUILTIN, args, null())
    py_decref(args)
    return result


# ---- members of the views ----------------------------------------------------


def _view_member_name(member: int):
    if member == _VIEW_LEN:
        return cstr("__len__")
    if member == _VIEW_ITER:
        return cstr("__iter__")
    if member == _VIEW_REVERSED:
        return cstr("__reversed__")
    if member == _VIEW_REPR:
        return cstr("__repr__")
    if member == _VIEW_MAPPING:
        return cstr("mapping")
    if member == _VIEW_CONTAINS:
        return cstr("__contains__")
    if member == _VIEW_ISDISJOINT:
        return cstr("isdisjoint")
    if member == _VIEW_EQ:
        return cstr("__eq__")
    if member == _VIEW_NE:
        return cstr("__ne__")
    if member == _VIEW_LT:
        return cstr("__lt__")
    if member == _VIEW_LE:
        return cstr("__le__")
    if member == _VIEW_GT:
        return cstr("__gt__")
    if member == _VIEW_GE:
        return cstr("__ge__")
    if member == _VIEW_AND:
        return cstr("__and__")
    if member == _VIEW_RAND:
        return cstr("__rand__")
    if member == _VIEW_OR:
        return cstr("__or__")
    if member == _VIEW_ROR:
        return cstr("__ror__")
    if member == _VIEW_SUB:
        return cstr("__sub__")
    if member == _VIEW_RSUB:
        return cstr("__rsub__")
    if member == _VIEW_XOR:
        return cstr("__xor__")
    return cstr("__rxor__")


def _view_member_call(args, member: int):
    """One call of a view member: CPython's arity and receiver checks, then
    the member's NEW result, or NULL with an exception."""
    name = _view_member_name(member)
    slots = stack_alloc(3 * C_POINTER_SIZE)
    wrapper: int = 0
    if member == _VIEW_REVERSED or member == _VIEW_MAPPING or member == _VIEW_ISDISJOINT:
        wrapper = 1
    expected: int = 1 if member >= _VIEW_CONTAINS else 0
    result = null()
    if py_builtin_member_begin(args, slots, cstr("dict_keys"), name, wrapper, expected) == 0:
        view = load_ptr(slots, 0)
        kind: int = py_dict_view_kind(view)
        if kind < 0 or (kind == _VALUES and member >= _VIEW_CONTAINS):
            py_builtin_member_receiver_error(wrapper, cstr("dict_keys"), name, view)
        elif expected == 0:
            result = _view_read(view, kind, member)
        else:
            other = py_tuple_get(load_ptr(slots, C_POINTER_SIZE), 0)
            if ptr_is_null(other) == 0:
                result = _view_operation(view, kind, member, other)
                py_decref(other)
    py_builtin_member_end(slots)
    return result


def _view_read(view, kind: int, member: int):
    if member == _VIEW_LEN:
        return py_int_from_i64(py_dict_view_len(view))
    if member == _VIEW_ITER:
        return py_dict_view_iter(view, kind)
    if member == _VIEW_REPR:
        return _view_repr(view, kind)
    mapping = py_instance_get_field(view, 0)
    if ptr_is_null(mapping) != 0:
        return null()
    result = null()
    if member == _VIEW_REVERSED:
        result = _reversed(mapping, kind)
    else:
        result = py_dict_view_new(mapping, _PROXY)
    py_decref(mapping)
    return result


def _view_operation(view, kind: int, member: int, other):
    if member == _VIEW_CONTAINS:
        found: int = py_dict_view_contains(view, kind, other)
        return null() if py_err_occurred() != 0 else _truth(found)
    if member == _VIEW_ISDISJOINT:
        return _disjoint(view, other)
    if member == _VIEW_EQ:
        return _compared(view, other, _OP_EQ)
    if member == _VIEW_NE:
        return _compared(view, other, _OP_NE)
    if member == _VIEW_LT:
        return _compared(view, other, _OP_LT)
    if member == _VIEW_LE:
        return _compared(view, other, _OP_LE)
    if member == _VIEW_GT:
        return _compared(view, other, _OP_GT)
    if member == _VIEW_GE:
        return _compared(view, other, _OP_GE)
    if member == _VIEW_AND or member == _VIEW_RAND:
        return _intersection(view, other)
    if member == _VIEW_ROR:
        return _combined(other, view, _VIEW_OR)
    if member == _VIEW_RSUB:
        return _combined(other, view, _VIEW_SUB)
    if member == _VIEW_RXOR:
        return _combined(other, view, _VIEW_XOR)
    return _combined(view, other, member)


def _view_len_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_LEN)


def _view_iter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_ITER)


def _view_reversed_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_REVERSED)


def _view_repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_REPR)


def _view_mapping_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_MAPPING)


def _view_contains_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_CONTAINS)


def _view_isdisjoint_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_ISDISJOINT)


def _view_eq_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_EQ)


def _view_ne_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_NE)


def _view_lt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_LT)


def _view_le_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_LE)


def _view_gt_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_GT)


def _view_ge_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_GE)


def _view_and_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_AND)


def _view_rand_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_RAND)


def _view_or_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_OR)


def _view_ror_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_ROR)


def _view_sub_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_SUB)


def _view_rsub_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_RSUB)


def _view_xor_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_XOR)


def _view_rxor_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _view_member_call(args, _VIEW_RXOR)


def _view_function(captures, member: int):
    # Each entry must appear in its own call: the compiler emits a function
    # address only there.
    name = _view_member_name(member)
    if member == _VIEW_LEN:
        return py_func_new_bound(_view_len_entry, captures, name, null())
    if member == _VIEW_ITER:
        return py_func_new_bound(_view_iter_entry, captures, name, null())
    if member == _VIEW_REVERSED:
        return py_func_new_bound(_view_reversed_entry, captures, name, null())
    if member == _VIEW_REPR:
        return py_func_new_bound(_view_repr_entry, captures, name, null())
    if member == _VIEW_MAPPING:
        return py_func_new_bound(_view_mapping_entry, captures, name, null())
    if member == _VIEW_CONTAINS:
        return py_func_new_bound(_view_contains_entry, captures, name, null())
    if member == _VIEW_ISDISJOINT:
        return py_func_new_bound(_view_isdisjoint_entry, captures, name, null())
    if member == _VIEW_EQ:
        return py_func_new_bound(_view_eq_entry, captures, name, null())
    if member == _VIEW_NE:
        return py_func_new_bound(_view_ne_entry, captures, name, null())
    if member == _VIEW_LT:
        return py_func_new_bound(_view_lt_entry, captures, name, null())
    if member == _VIEW_LE:
        return py_func_new_bound(_view_le_entry, captures, name, null())
    if member == _VIEW_GT:
        return py_func_new_bound(_view_gt_entry, captures, name, null())
    if member == _VIEW_GE:
        return py_func_new_bound(_view_ge_entry, captures, name, null())
    if member == _VIEW_AND:
        return py_func_new_bound(_view_and_entry, captures, name, null())
    if member == _VIEW_RAND:
        return py_func_new_bound(_view_rand_entry, captures, name, null())
    if member == _VIEW_OR:
        return py_func_new_bound(_view_or_entry, captures, name, null())
    if member == _VIEW_ROR:
        return py_func_new_bound(_view_ror_entry, captures, name, null())
    if member == _VIEW_SUB:
        return py_func_new_bound(_view_sub_entry, captures, name, null())
    if member == _VIEW_RSUB:
        return py_func_new_bound(_view_rsub_entry, captures, name, null())
    if member == _VIEW_XOR:
        return py_func_new_bound(_view_xor_entry, captures, name, null())
    return py_func_new_bound(_view_rxor_entry, captures, name, null())


# ---- members of mappingproxy ---------------------------------------------------


def _proxy_member_name(member: int):
    if member == _PROXY_LEN:
        return cstr("__len__")
    if member == _PROXY_ITER:
        return cstr("__iter__")
    if member == _PROXY_REVERSED:
        return cstr("__reversed__")
    if member == _PROXY_REPR:
        return cstr("__repr__")
    if member == _PROXY_STR:
        return cstr("__str__")
    if member == _PROXY_GETITEM:
        return cstr("__getitem__")
    if member == _PROXY_CONTAINS:
        return cstr("__contains__")
    if member == _PROXY_EQ:
        return cstr("__eq__")
    if member == _PROXY_NE:
        return cstr("__ne__")
    if member == _PROXY_OR:
        return cstr("__or__")
    if member == _PROXY_ROR:
        return cstr("__ror__")
    if member == _PROXY_GET:
        return cstr("get")
    if member == _PROXY_KEYS:
        return cstr("keys")
    if member == _PROXY_VALUES:
        return cstr("values")
    if member == _PROXY_ITEMS:
        return cstr("items")
    if member == _PROXY_HASH:
        return cstr("__hash__")
    if member == _PROXY_IOR:
        return cstr("__ior__")
    if member == _PROXY_NEW:
        return cstr("__new__")
    return cstr("copy")


def _proxy_member_call(args, member: int):
    """One call of a mappingproxy member, answered by the mapping."""
    name = _proxy_member_name(member)
    slots = stack_alloc(3 * C_POINTER_SIZE)
    wrapper: int = 0
    if member == _PROXY_REVERSED or (member >= _PROXY_GET and member <= _PROXY_COPY):
        wrapper = 1
    expected: int = 0
    if (member >= _PROXY_GETITEM and member <= _PROXY_ROR) or member == _PROXY_IOR:
        expected = 1
    if member == _PROXY_GET:
        expected = -1  # one or two: dict.get checks them
    result = null()
    if py_builtin_member_begin(args, slots, cstr("mappingproxy"), name, wrapper, expected) == 0:
        proxy = load_ptr(slots, 0)
        if _instance_kind(proxy) != _PROXY:
            py_builtin_member_receiver_error(wrapper, cstr("mappingproxy"), name, proxy)
        else:
            mapping = py_instance_get_field(proxy, 0)
            if ptr_is_null(mapping) == 0:
                result = _proxy_answer(mapping, slots, member, name)
                py_decref(mapping)
    py_builtin_member_end(slots)
    return result


def _proxy_answer(mapping, slots, member: int, name):
    if member == _PROXY_LEN:
        length: int = py_obj_len(mapping)
        return null() if py_err_occurred() != 0 else py_int_from_i64(length)
    if member == _PROXY_HASH:
        value: int = py_obj_hash(mapping)
        return null() if py_err_occurred() != 0 else py_int_from_i64(value)
    if member == _PROXY_IOR:
        py_raise_owned(py_exc_new(3, cstr("'|=' is not supported by mappingproxy; use '|' instead")))
        return null()
    if member == _PROXY_ITER:
        return py_obj_iter(mapping)
    if member == _PROXY_REVERSED:
        return _reversed_mapping(mapping)
    if member == _PROXY_REPR:
        return _wrapped_repr(cstr("mappingproxy"), py_obj_repr(mapping))
    if member == _PROXY_STR:
        return py_obj_str(mapping)
    if member >= _PROXY_GET:
        method = py_obj_getattr(mapping, name)
        if ptr_is_null(method) != 0:
            return null()
        answer = py_obj_call(method, load_ptr(slots, C_POINTER_SIZE), null())
        py_decref(method)
        return answer
    other = py_tuple_get(load_ptr(slots, C_POINTER_SIZE), 0)
    if ptr_is_null(other) != 0:
        return null()
    result = null()
    if member == _PROXY_GETITEM:
        result = py_dict_getitem(mapping, other)
    elif member == _PROXY_CONTAINS:
        found: int = py_obj_contains(mapping, other)
        if py_err_occurred() == 0:
            result = _truth(found)
    else:
        # Another proxy stands for its mapping.
        right = other
        if _instance_kind(other) == _PROXY:
            right = py_instance_get_field(other, 0)
        else:
            py_incref(right)
        if member == _PROXY_EQ:
            result = py_obj_richcompare(mapping, right, _OP_EQ)
        elif member == _PROXY_NE:
            result = py_obj_richcompare(mapping, right, _OP_NE)
        elif member == _PROXY_OR:
            result = py_obj_or(mapping, right)
        else:
            result = py_obj_or(right, mapping)
        py_decref(right)
    py_decref(other)
    return result


def _proxy_len_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_LEN)


def _proxy_iter_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_ITER)


def _proxy_reversed_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_REVERSED)


def _proxy_repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_REPR)


def _proxy_str_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_STR)


def _proxy_getitem_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_GETITEM)


def _proxy_contains_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_CONTAINS)


def _proxy_eq_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_EQ)


def _proxy_ne_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_NE)


def _proxy_or_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_OR)


def _proxy_ror_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_ROR)


def _proxy_get_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_GET)


def _proxy_keys_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_KEYS)


def _proxy_values_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_VALUES)


def _proxy_items_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_ITEMS)


def _proxy_copy_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_COPY)


def _proxy_hash_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_HASH)


def _proxy_ior_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    return _proxy_member_call(args, _PROXY_IOR)


def _proxy_new_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    """mappingproxy(mapping): what a program calls types.MappingProxyType."""
    slots = stack_alloc(3 * C_POINTER_SIZE)
    py_builtin_member_args(args, slots)
    given = load_ptr(slots, C_POINTER_SIZE)
    keywords = load_ptr(slots, 2 * C_POINTER_SIZE)
    count: int = py_tuple_len(given)
    mapping = null()
    result = null()
    if count == 1:
        mapping = py_tuple_get(given, 0)
    elif count == 0 and ptr_is_null(keywords) == 0:
        key = py_str_new(cstr("mapping"), 7)
        mapping = py_dict_get(keywords, key)
        py_decref(key)
    if count > 1:
        py_raise_owned(py_exc_new(3, cstr("mappingproxy() takes at most 1 argument")))
    elif ptr_is_null(mapping) != 0:
        if py_err_occurred() == 0:
            py_raise_owned(py_exc_new(3, cstr("mappingproxy() missing required argument 'mapping' (pos 1)")))
    else:
        if _is_mapping(mapping) != 0:
            result = py_dict_view_new(mapping, _PROXY)
        elif py_err_occurred() == 0:
            py_raise_type_named_error(cstr("mappingproxy() argument must be a mapping, not "), mapping, cstr(""))
        py_decref(mapping)
    py_builtin_member_end(slots)
    return result


def _is_mapping(value) -> int:
    """PyMapping_Check for what mappingproxy() accepts: anything with items
    but a list or a tuple."""
    if is_tagged_int(value) != 0:
        return 0
    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_DICT:
        return 1
    if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
        return 0
    cls = py_type_builtin(value)
    if ptr_is_null(cls) != 0:
        return 0
    found = py_obj_getattr_maybe(cls, cstr("__getitem__"))
    py_decref(cls)
    if ptr_is_null(found) != 0:
        return 0
    py_decref(found)
    return 1


def _proxy_function(captures, member: int):
    # Each entry must appear in its own call: the compiler emits a function
    # address only there.
    name = _proxy_member_name(member)
    if member == _PROXY_LEN:
        return py_func_new_bound(_proxy_len_entry, captures, name, null())
    if member == _PROXY_ITER:
        return py_func_new_bound(_proxy_iter_entry, captures, name, null())
    if member == _PROXY_REVERSED:
        return py_func_new_bound(_proxy_reversed_entry, captures, name, null())
    if member == _PROXY_REPR:
        return py_func_new_bound(_proxy_repr_entry, captures, name, null())
    if member == _PROXY_STR:
        return py_func_new_bound(_proxy_str_entry, captures, name, null())
    if member == _PROXY_GETITEM:
        return py_func_new_bound(_proxy_getitem_entry, captures, name, null())
    if member == _PROXY_CONTAINS:
        return py_func_new_bound(_proxy_contains_entry, captures, name, null())
    if member == _PROXY_EQ:
        return py_func_new_bound(_proxy_eq_entry, captures, name, null())
    if member == _PROXY_NE:
        return py_func_new_bound(_proxy_ne_entry, captures, name, null())
    if member == _PROXY_OR:
        return py_func_new_bound(_proxy_or_entry, captures, name, null())
    if member == _PROXY_ROR:
        return py_func_new_bound(_proxy_ror_entry, captures, name, null())
    if member == _PROXY_GET:
        return py_func_new_bound(_proxy_get_entry, captures, name, null())
    if member == _PROXY_KEYS:
        return py_func_new_bound(_proxy_keys_entry, captures, name, null())
    if member == _PROXY_VALUES:
        return py_func_new_bound(_proxy_values_entry, captures, name, null())
    if member == _PROXY_ITEMS:
        return py_func_new_bound(_proxy_items_entry, captures, name, null())
    if member == _PROXY_HASH:
        return py_func_new_bound(_proxy_hash_entry, captures, name, null())
    if member == _PROXY_IOR:
        return py_func_new_bound(_proxy_ior_entry, captures, name, null())
    if member == _PROXY_NEW:
        return py_func_new_bound(_proxy_new_entry, captures, name, null())
    return py_func_new_bound(_proxy_copy_entry, captures, name, null())


# ---- the classes ---------------------------------------------------------------


def _install(cls, kind: int, member: int) -> int:
    captures = py_builtin_member_captures()
    if ptr_is_null(captures) != 0:
        return -1
    function = null()
    name = null()
    if kind == _PROXY:
        name = _proxy_member_name(member)
        function = _proxy_function(captures, member)
    else:
        name = _view_member_name(member)
        function = _view_function(captures, member)
    py_decref(captures)
    if ptr_is_null(function) == 0 and kind != _PROXY and member == _VIEW_MAPPING:
        getter = function
        function = py_property_new(getter, null(), null())
        py_decref(getter)
    if ptr_is_null(function) != 0:
        return -1
    status: int = py_class_setattr_raw(cls, name, function)
    if kind == _PROXY and member >= _PROXY_HASH:
        # hash(), |= and a call of the class look in the method table.
        py_class_add_method(cls, name, function)
    py_decref(function)
    return status


def _class_new(kind: int):
    fields = stack_alloc(C_POINTER_SIZE)
    store_ptr(fields, 0, cstr("__pcc_map__"))
    cls = py_class_new_builtin(_class_name(kind), null(), 0, fields, 1)
    if ptr_is_null(cls) != 0:
        return null()
    count: int = _VIEW_MEMBERS
    if kind == _PROXY:
        count = _PROXY_MEMBERS
    elif kind == _VALUES:
        # Values are not hashable in general: no set behaviour.
        count = _VIEW_CONTAINS
    member: int = 0
    while member < count:
        if _install(cls, kind, member) != 0:
            py_runtime_error_if_unset(_class_name(kind), cstr("member installation failed"))
            return null()
        member = member + 1
    if kind == _PROXY:
        # A match pattern takes the instances for mappings.
        py_class_mark_pattern_kind(cls, 2)
    elif kind != _VALUES:
        none = global_load_ptr("py_None")
        if py_class_setattr_raw(cls, cstr("__hash__"), none) != 0:
            return null()
        # hash() looks in the method table, attribute access in the namespace.
        py_class_add_method(cls, cstr("__hash__"), none)
    py_class_mark_slots_only(cls)
    return cls


def _class(kind: int):
    """The class of one kind, borrowed: immortal and made once."""
    classes = global_addr("pcc_dict_view_classes")
    address: int = atomic_load_i64(classes, kind * 8, "acquire")
    if address != 0:
        return int_to_ptr(address)
    made = _class_new(kind)
    if ptr_is_null(made) != 0:
        return null()
    # The first class published is every caller's; a builtin class is
    # immortal, so a losing one needs no release.
    address = atomic_cas_i64(classes, kind * 8, 0, ptr_to_int(made), "acq_rel", "acquire")
    if address == 0:
        address = ptr_to_int(made)
    return int_to_ptr(address)
