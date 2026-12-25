"""Assignment to ``cls.__bases__``.

The class and every class below it get the method resolution order that a
class statement over the new bases would give them. A class made for that
moment computes each one, so its errors are those of a class statement; an
error gives all of them their former order back.

An instance keeps its slots. The fields of a new base that the class does not
lay out live in the instance dictionary, and one that both have may lie
elsewhere, so the compiled methods of the base must reach fields by name
(_FIELDS_OPEN of py_class_create.py). The compiled code around the class must
not have settled what it inherits (_BASES_OPEN): inner_subclasses.py finds the
programs that need both, and any other assignment is refused.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_TYPE_TUPLE, PYCLASSOBJECT_BASES_OFFSET, PYCLASSOBJECT_FIELD_NAMES_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET, PYCLASSOBJECT_N_BASES_OFFSET, PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET, PYCLASSOBJECT_NAME_OFFSET, PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
)

from pcc.extern import c_abi_export, c_bool, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_rmw_i32, atomic_rmw_i64, atomic_store_i32, cstr, free, global_addr, load_i32, load_ptr,
    malloc, null, ptr_add, ptr_eq, ptr_is_null, stack_alloc, store_i32, store_ptr,
)

_bump_class_attr_cache_epoch = extern("pcc_class_bump_class_attr_cache_epoch", (), c_void)
_class_bases_tuple = extern("pcc_class_bases_tuple", (c_ptr,), c_ptr)
_class_best_base = extern("pcc_class_best_base", (c_ptr,), c_ptr)
_class_enter_list_last = extern("pcc_class_enter_list_last", (c_ptr,), c_int64)
_class_is_immutable = extern("pcc_class_is_immutable", (c_ptr,), c_int64)
_class_mro_holds = extern("pcc_class_mro_holds", (c_ptr, c_ptr), c_int64)
_class_note_described_fields = extern("pcc_class_note_described_fields", (c_ptr,), c_void)
_class_solid_base = extern("pcc_class_solid_base", (c_ptr,), c_ptr)
_class_subclasses = extern("pcc_class_subclasses", (c_ptr,), c_ptr)
_fields_may_move = extern("pcc_class_fields_may_move", (c_ptr, c_ptr, c_int64), c_int64)
_instances_have_dict = extern("pcc_class_instances_have_dict", (c_ptr,), c_int64)
_object_root = extern("pcc_class_object_root", (), c_ptr)
pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
_ptr_is_class = extern("pcc_class_ptr_is_class", (c_ptr,), c_bool)
py_class_new = extern("py_class_new", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_takes_weakrefs = extern("py_class_takes_weakrefs", (c_ptr,), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_payload = extern("py_tuple_payload", (c_ptr,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
_refuse_final_base = extern("pcc_class_refuse_final_base", (c_ptr,), c_int64)
_strs_eq = extern("pcc_class_strs_eq", (c_ptr, c_ptr), c_int64)
_super_raise_message = extern("pcc_class_super_raise_message", (c_int64, c_ptr, c_int64), c_ptr)

_TYPE_ERROR = 3
_NOT_IMPLEMENTED_ERROR = 11
_MEMORY_ERROR = 19
# Of py_class_create.py: what a class takes from its bases, the mark of a class
# whose instances keep a field of a base elsewhere, and that of one whose bases
# the code around it does not know.
_INHERITED_HOOKS = 2061
_FIELDS_MOVED = 2048
_BASES_OPEN = 4096


def _class_name(cls):
    return load_ptr(cls, PYCLASSOBJECT_NAME_OFFSET)


def _item(values, index: int):
    """Item ``index`` of a tuple, borrowed."""
    return pcc_gc_load_ptr(values, ptr_add(values, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))


def _error(kind: int, first, second, third, fourth) -> int:
    parts = stack_alloc(4 * C_POINTER_SIZE)
    store_ptr(parts, 0, first)
    store_ptr(parts, C_POINTER_SIZE, second)
    store_ptr(parts, 2 * C_POINTER_SIZE, third)
    store_ptr(parts, 3 * C_POINTER_SIZE, fourth)
    _super_raise_message(kind, parts, 4)
    return -1


def _refuse_value(cls, first, middle, value, last) -> int:
    parts = stack_alloc(5 * C_POINTER_SIZE)
    shown = py_obj_type_name(value)
    store_ptr(parts, 0, first)
    store_ptr(parts, C_POINTER_SIZE, _class_name(cls))
    store_ptr(parts, 2 * C_POINTER_SIZE, middle)
    store_ptr(parts, 3 * C_POINTER_SIZE, py_str_utf8(shown))
    store_ptr(parts, 4 * C_POINTER_SIZE, last)
    _super_raise_message(_TYPE_ERROR, parts, 5)
    py_decref(shown)
    return -1


def _check_value(cls, value) -> int:
    """-1 with CPython's TypeError unless ``value`` is a tuple of classes that
    a class statement may name."""
    bases = py_tuple_payload(value)
    if ptr_is_null(bases) != 0:
        return _refuse_value(cls, cstr("can only assign tuple to "), cstr(".__bases__, not "), value, cstr(""))
    count: int = py_tuple_len(bases)
    if count == 0:
        return _error(_TYPE_ERROR, cstr("can only assign non-empty tuple to "), _class_name(cls),
                      cstr(".__bases__, not ()"), cstr(""))
    index: int = 0
    while index < count:
        base = _item(bases, index)
        if not _ptr_is_class(base):
            if pcc_capi_is_type_object_value(base) != 0:
                return _error(_NOT_IMPLEMENTED_ERROR, cstr("an extension type in "), _class_name(cls),
                              cstr(".__bases__"), cstr(""))
            return _refuse_value(cls, cstr(""), cstr(".__bases__ must be tuple of classes, not '"), base, cstr("'"))
        if _refuse_final_base(base) != 0:
            return -1
        index = index + 1
    return 0


def _choose_base(cls, bases):
    """The new ``cls.__base__``, borrowed, or NULL with CPython's TypeError for
    a base that derives from ``cls`` and for bases whose instances conflict."""
    count: int = py_tuple_len(bases)
    index: int = 0
    while index < count:
        if _class_mro_holds(_item(bases, index), cls) != 0:
            _error(_TYPE_ERROR, cstr("a __bases__ item causes an inheritance cycle"), cstr(""), cstr(""), cstr(""))
            return null()
        index = index + 1
    best = _item(bases, 0)
    winner = _class_solid_base(best)
    index = 1
    while index < count:
        solid = _class_solid_base(_item(bases, index))
        if _class_mro_holds(winner, solid) == 0:
            if _class_mro_holds(solid, winner) == 0:
                _error(_TYPE_ERROR, cstr("multiple bases have instance lay-out conflict"), cstr(""), cstr(""), cstr(""))
                return null()
            winner = solid
            best = _item(bases, index)
        index = index + 1
    return best


def _same_slots(first, second) -> int:
    """Whether two classes add equal ``__slots__`` to the same base."""
    if _class_is_immutable(first) != 0 or _class_is_immutable(second) != 0:
        return 0
    if ptr_eq(_class_best_base(first), _class_best_base(second)) == 0:
        return 0
    count: int = load_i32(first, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if load_i32(second, PYCLASSOBJECT_N_FIELDS_OFFSET) != count:
        return 0
    names = load_ptr(first, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    others = load_ptr(second, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    index: int = 0
    while index < count:
        name = load_ptr(names, index * C_POINTER_SIZE)
        found: int = 0
        position: int = 0
        while position < count and found == 0:
            found = _strs_eq(load_ptr(others, position * C_POINTER_SIZE), name)
            position = position + 1
        if found == 0:
            return 0
        index = index + 1
    return 1


def _check_layout(cls, best) -> int:
    """-1 with CPython's TypeError unless an instance of ``cls`` has the shape
    that its new ``__base__`` gives it."""
    former = _class_best_base(cls)
    fits: int = 1
    if _instances_have_dict(best) != 0 and _instances_have_dict(cls) == 0:
        fits = 0
    elif py_class_takes_weakrefs(best) != 0 and py_class_takes_weakrefs(cls) == 0:
        fits = 0
    else:
        solid = _class_solid_base(best)
        other = _class_solid_base(former)
        if ptr_eq(solid, other) == 0:
            fits = _same_slots(solid, other)
    if py_err_occurred() != 0:
        return -1
    if fits != 0:
        return 0
    parts = stack_alloc(5 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("__bases__ assignment: '"))
    store_ptr(parts, C_POINTER_SIZE, _class_name(best))
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' object layout differs from '"))
    store_ptr(parts, 3 * C_POINTER_SIZE, _class_name(former))
    store_ptr(parts, 4 * C_POINTER_SIZE, cstr("'"))
    _super_raise_message(_TYPE_ERROR, parts, 5)
    return -1


def _runs_alone() -> int:
    """Whether no other thread can still read a table that was replaced."""
    return 1 if atomic_rmw_i64("add", global_addr("pcc_live_thread_count_py"), 0, 0, "seq_cst") <= 1 else 0


def _put_classes(cls, table: int, size: int, classes, owned: int) -> int:
    """Make ``classes``, a tuple, the bases or the method resolution order of
    ``cls``: the array at offset ``table`` with its length at ``size``.

    A reader in another thread may have the former length already, so the new
    array has as many entries. With another thread the former one, which that
    thread may be reading, is never freed and keeps its classes. The array and
    its length change without a safepoint in between: the collector looks at
    them only at one.
    """
    count: int = py_tuple_len(classes)
    former = load_ptr(cls, table)
    former_count: int = load_i32(cls, size)
    room: int = former_count if former_count > count else count
    fresh = malloc(room * C_POINTER_SIZE)
    if ptr_is_null(fresh) != 0:
        return _error(_MEMORY_ERROR, cstr("class layout: out of memory"), cstr(""), cstr(""), cstr(""))
    root = _object_root()
    index: int = 0
    while index < room:
        entry = root
        if index < count:
            entry = _item(classes, index)
            if owned != 0:
                py_incref(entry)
        store_ptr(fresh, index * C_POINTER_SIZE, entry)
        index = index + 1
    pcc_py_gc_minor_graph_lock()
    store_ptr(cls, table, fresh)
    atomic_store_i32(cls, size, count, "release")
    pcc_py_gc_minor_graph_unlock()
    if ptr_is_null(former) == 0 and _runs_alone() != 0:
        index = 0
        while owned != 0 and index < former_count:
            py_decref(load_ptr(former, index * C_POINTER_SIZE))
            index = index + 1
        free(former)
    return 0


def _put_order(cls, order) -> int:
    return _put_classes(cls, PYCLASSOBJECT_MRO_OFFSET, PYCLASSOBJECT_N_MRO_OFFSET, order, 0)


def _order_tuple(source, first):
    """NEW tuple: the method resolution order of the class ``source`` with
    ``first`` in its own place."""
    count: int = load_i32(source, PYCLASSOBJECT_N_MRO_OFFSET)
    entries = load_ptr(source, PYCLASSOBJECT_MRO_OFFSET)
    order = py_tuple_new(count)
    if ptr_is_null(order) != 0:
        return null()
    py_tuple_set_item(order, 0, first)
    index: int = 1
    while index < count:
        py_tuple_set_item(order, index, pcc_gc_load_ptr(source, ptr_add(entries, index * C_POINTER_SIZE)))
        index = index + 1
    return order


def _order_from_bases(cls):
    """NEW tuple: the method resolution order that the bases of ``cls`` give
    it, or NULL with an exception."""
    if (load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET) & _BASES_OPEN) == 0:
        _error(_NOT_IMPLEMENTED_ERROR, cstr("the bases of class '"), _class_name(cls),
               cstr("' are settled: the program was compiled without an assignment to them"), cstr(""))
        return null()
    bases = _class_bases_tuple(cls)
    if ptr_is_null(bases) != 0:
        return null()
    probe = py_class_new(_class_name(cls), ptr_add(bases, PYTUPLEOBJECT_ITEMS_OFFSET), py_tuple_len(bases), null(), -1)
    py_decref(bases)
    if ptr_is_null(probe) != 0:
        if py_err_occurred() == 0:
            _error(_MEMORY_ERROR, cstr("class layout: out of memory"), cstr(""), cstr(""), cstr(""))
        return null()
    order = null()
    names = load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET)
    movable: int = _fields_may_move(probe, names, load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET))
    if movable == 0:
        _error(_NOT_IMPLEMENTED_ERROR, cstr("a new base of class '"), _class_name(cls),
               cstr("' was compiled for instances with its own layout"), cstr(""))
    else:
        order = _order_tuple(probe, cls)
        hooks: int = load_i32(probe, PYCLASSOBJECT_STORE_HOOKS_OFFSET) & _INHERITED_HOOKS
        if movable == 2:
            hooks = hooks | _FIELDS_MOVED
            store_i32(global_addr("pcc_class_fields_moved"), 0, 1)
        atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, hooks, "relaxed")
    py_decref(probe)
    return order


def _follow_bases(cls, changed) -> int:
    """Renew the method resolution orders of ``cls`` and then of the classes
    below it. ``changed`` gets each class and its former order."""
    order = _order_from_bases(cls)
    if ptr_is_null(order) != 0:
        return -1
    former = _order_tuple(cls, cls)
    if ptr_is_null(former) == 0:
        py_list_append(changed, cls)
        py_list_append(changed, former)
        py_decref(former)
    status: int = -1
    if py_err_occurred() == 0:
        status = _put_order(cls, order)
    py_decref(order)
    if status != 0:
        return -1
    subclasses = _class_subclasses(cls)
    if ptr_is_null(subclasses) != 0:
        return -1
    index: int = 0
    while status == 0 and index < py_list_len(subclasses):
        subclass = py_list_get(subclasses, index)
        status = _follow_bases(subclass, changed)
        py_decref(subclass)
        index = index + 1
    py_decref(subclasses)
    return status


def _finish(changed, status: int) -> None:
    """After an error the classes take their former orders back, the last one
    first; otherwise each looks for descriptors under its fields' names."""
    index: int = py_list_len(changed) - 2
    while index >= 0:
        cls = py_list_get(changed, index)
        if status != 0:
            former = py_list_get(changed, index + 1)
            _put_order(cls, former)
            py_decref(former)
        else:
            _class_note_described_fields(cls)
        py_decref(cls)
        index = index - 2


@c_abi_export("pcc_class_set_bases")
def _class_set_bases(cls, value) -> int:
    """``cls.__bases__ = value`` for a class whose attributes can be set."""
    if _check_value(cls, value) != 0:
        return -1
    bases = py_tuple_payload(value)
    best = _choose_base(cls, bases)
    if ptr_is_null(best) != 0 or _check_layout(cls, best) != 0:
        return -1
    changed = py_list_new(0)
    # The former orders name the former bases, which the class gives up first.
    former = _class_bases_tuple(cls)
    status: int = -1
    if ptr_is_null(changed) == 0 and ptr_is_null(former) == 0:
        status = _put_classes(cls, PYCLASSOBJECT_BASES_OFFSET, PYCLASSOBJECT_N_BASES_OFFSET, bases, 1)
        if status == 0:
            status = _follow_bases(cls, changed)
            if status != 0:
                _put_classes(cls, PYCLASSOBJECT_BASES_OFFSET, PYCLASSOBJECT_N_BASES_OFFSET, former, 1)
            _bump_class_attr_cache_epoch()
            _finish(changed, status)
            _bump_class_attr_cache_epoch()
            if status == 0:
                # Its bases list their subclasses in the order they got them.
                _class_enter_list_last(cls)
    if ptr_is_null(changed) == 0:
        py_decref(changed)
    if ptr_is_null(former) == 0:
        py_decref(former)
    return status
