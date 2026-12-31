"""The MRO of a C type and the slots it inherits (CPython's type_ready).

``PyType_Ready`` calls ``pcc_capi_type_inherit`` once a type has its own slots.
It gives the type its ``tp_base``, ``tp_bases`` and ``tp_mro``, has the type's
dictionary filled with what the type defines itself, then adds what
CPython's ``inherit_special`` takes from ``tp_base`` (sizes, the collector's
slots, the ``*_SUBCLASS`` flags) and what ``inherit_slots`` takes from every
class of the MRO in turn. Slot dispatch therefore reads an object's own type.

``tp_mro`` holds type objects only: a pcc class stands in it as its type
object, a builtin class as its token.  ``tp_mro`` is NULL in a pcc class's type
object, which answers from the MRO of its class, and in a token, which
answers from its ``tp_base``.

Owned surface (stable C ABI names):

  pcc_capi_type_inherit, pcc_capi_type_mro_at, pcc_capi_type_derives,
  pcc_capi_type_mro_classes, pcc_capi_type_bases_classes,
  pcc_capi_type_base_class
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_CLASS, PY_TYPE_TUPLE

from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i64,
    store_ptr,
)

malloc_c = extern("malloc", (c_int64,), c_ptr)
free_c = extern("free", (c_ptr,), c_void)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
PyTuple_GetItem = extern("PyTuple_GetItem", (c_ptr, c_int64), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
PyErr_NoMemory = extern("PyErr_NoMemory", (), c_ptr)
PyType_Ready = extern("PyType_Ready", (c_ptr,), c_int32)
pcc_capi_raise_parts = extern("pcc_capi_raise_parts", (c_int64, c_ptr, c_int64), c_void)
pcc_capi_raise_type_named = extern("pcc_capi_raise_type_named", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
pcc_capi_class_to_type = extern("pcc_capi_class_to_type", (c_ptr,), c_ptr)
pcc_capi_class_type_owner = extern("pcc_capi_class_type_owner", (c_ptr,), c_ptr)
pcc_capi_type_to_class = extern("pcc_capi_type_to_class", (c_ptr,), c_ptr)
pcc_capi_type_has_class = extern("pcc_capi_type_has_class", (c_ptr,), c_int64)
pcc_capi_type_fill_dict = extern("pcc_capi_type_fill_dict", (c_ptr,), c_int32)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)

# The raw work arrays below hold 512 words: an MRO of at most 511 classes.


# --- the MRO -----------------------------------------------------------


def _listed(entries, count: int, type_obj) -> int:
    index: int = 0
    while index < count:
        if ptr_eq(load_ptr(entries, index * 8), type_obj):
            return 1
        index += 1
    return 0


def _append(entries, count: int, type_obj) -> int:
    if ptr_is_null(type_obj) or count >= 511 or _listed(entries, count, type_obj) != 0:
        return count
    store_ptr(entries, count * 8, type_obj)
    return count + 1


def _linearize(base, entries, count: int) -> int:
    """Append the MRO of ``base``, object left to the caller, to ``entries``."""
    root = global_addr("PyBaseObject_Type")
    mro = load_ptr(base, 352)  # tp_mro
    index: int = 0
    if not ptr_is_null(mro):
        size: int = py_tuple_len(mro)
        while index < size:
            entry = PyTuple_GetItem(mro, index)
            if not ptr_eq(entry, root):
                count = _append(entries, count, entry)
            index += 1
        return count
    cls = pcc_capi_class_type_owner(base)
    if not ptr_is_null(cls):
        classes = load_ptr(cls, 48)  # the pcc class's own MRO
        length: int = load_i32(cls, 40)
        while index < length and not ptr_is_null(classes):
            entry = pcc_capi_class_to_type(load_ptr(classes, index * 8))
            if not ptr_is_null(entry) and not ptr_eq(entry, root):
                if ptr_is_null(pcc_capi_class_type_owner(entry)):
                    # A token or a C type brings its own bases.
                    count = _linearize(entry, entries, count)
                else:
                    count = _append(entries, count, entry)
            index += 1
    # A base the class's MRO does not list (dict, for a dict subclass) is on
    # tp_base; a token's bases are there as well.
    current = base
    guard: int = 0
    while not ptr_is_null(current) and guard < 64:
        if not ptr_eq(current, root):
            count = _append(entries, count, current)
        current = load_ptr(current, 264)  # tp_base
        guard += 1
    return count


def _in_a_tail(rows, sizes, places, row_count: int, candidate) -> int:
    row: int = 0
    while row < row_count:
        entries = load_ptr(rows, row * 8)
        index: int = load_i64(places, row * 8) + 1
        size: int = load_i64(sizes, row * 8)
        while index < size:
            if ptr_eq(load_ptr(entries, index * 8), candidate):
                return 1
            index += 1
        row += 1
    return 0


def _merge(rows, sizes, places, row_count: int, out, count: int) -> int:
    """C3: the merged length, or -1 when the orders contradict each other."""
    while count < 511:
        chosen = null()
        pending: int = 0
        row: int = 0
        while row < row_count and ptr_is_null(chosen):
            place: int = load_i64(places, row * 8)
            if place < load_i64(sizes, row * 8):
                pending = 1
                candidate = load_ptr(load_ptr(rows, row * 8), place * 8)
                if _in_a_tail(rows, sizes, places, row_count, candidate) == 0:
                    chosen = candidate
            row += 1
        if pending == 0:
            return count
        if ptr_is_null(chosen):
            return -1
        store_ptr(out, count * 8, chosen)
        count += 1
        row = 0
        while row < row_count:
            place = load_i64(places, row * 8)
            if place < load_i64(sizes, row * 8):
                if ptr_eq(load_ptr(load_ptr(rows, row * 8), place * 8), chosen):
                    store_i64(places, row * 8, place + 1)
            row += 1
    return -1


def _base_type(bases, index: int) -> c_ptr:
    """The type object of one entry of ``tp_bases``."""
    base = PyTuple_GetItem(bases, index)
    if ptr_is_null(base) or is_tagged_int(base):
        return null()
    return pcc_capi_class_to_type(base)


def _bare_name(type_obj) -> c_ptr:
    """``__name__``: what follows the last dot of ``tp_name``."""
    name = load_ptr(type_obj, 32)  # tp_name
    start = name
    index: int = 0
    while load_i8(name, index) != 0:
        if load_i8(name, index) == 46:
            start = ptr_add(name, index + 1)
        index += 1
    return start


def _raise_order_conflict(rows, sizes, places, row_count: int) -> None:
    """CPython's TypeError for bases that C3 cannot order. It names the next
    class of every row that is not used up."""
    heads = malloc_c(row_count * 24 + 8)
    if ptr_is_null(heads):
        PyErr_NoMemory()
        return
    parts = ptr_add(heads, row_count * 8)
    store_ptr(parts, 0, cstr("Cannot create a consistent method resolution order (MRO) for bases "))
    named: int = 0
    count: int = 1
    row: int = 0
    while row < row_count:
        place: int = load_i64(places, row * 8)
        if place < load_i64(sizes, row * 8):
            head = load_ptr(load_ptr(rows, row * 8), place * 8)
            if _listed(heads, named, head) == 0:
                if named > 0:
                    store_ptr(parts, count * 8, cstr(", "))
                    count += 1
                store_ptr(heads, named * 8, head)
                store_ptr(parts, count * 8, _bare_name(head))
                named += 1
                count += 1
        row += 1
    pcc_capi_raise_parts(3, parts, count)  # PY_EXC_TYPEERROR
    free_c(heads)


def _merged_mro(type_obj, bases, out) -> int:
    """Fill ``out`` with the MRO of ``type_obj``; its length, or -1 with an
    exception."""
    base_count: int = py_tuple_len(bases)
    store_ptr(out, 0, type_obj)
    if base_count == 1:
        count: int = _linearize(_base_type(bases, 0), out, 1)
        return _append(out, count, global_addr("PyBaseObject_Type"))
    row_count: int = base_count + 1
    # rows, sizes and places: one word each per row, then the rows themselves.
    work = malloc_c(row_count * 24 + row_count * 4096)
    if ptr_is_null(work):
        PyErr_NoMemory()
        return -1
    sizes = ptr_add(work, row_count * 8)
    places = ptr_add(work, row_count * 16)
    storage = ptr_add(work, row_count * 24)
    direct = ptr_add(storage, base_count * 4096)
    direct_count: int = 0
    index: int = 0
    while index < base_count:
        base = _base_type(bases, index)
        row = ptr_add(storage, index * 4096)
        store_ptr(work, index * 8, row)
        store_i64(places, index * 8, 0)
        store_i64(sizes, index * 8, _append(row, _linearize(base, row, 0), global_addr("PyBaseObject_Type")))
        store_ptr(direct, direct_count * 8, base)
        direct_count += 1
        index += 1
    store_ptr(work, base_count * 8, direct)
    store_i64(places, base_count * 8, 0)
    store_i64(sizes, base_count * 8, direct_count)
    count = _merge(work, sizes, places, row_count, out, 1)
    if count < 0:
        _raise_order_conflict(work, sizes, places, row_count)
        free_c(work)
        return -1
    free_c(work)
    return _append(out, count, global_addr("PyBaseObject_Type"))


def _set_mro(type_obj) -> int:
    bases = load_ptr(type_obj, 344)  # tp_bases
    entries = malloc_c(4096)
    if ptr_is_null(entries):
        PyErr_NoMemory()
        return -1
    count: int = _merged_mro(type_obj, bases, entries)
    if count < 0:
        free_c(entries)
        return -1
    mro = py_tuple_new(count)
    if ptr_is_null(mro):
        free_c(entries)
        return -1
    index: int = 0
    while index < count:
        py_tuple_set_item(mro, index, load_ptr(entries, index * 8))
        index += 1
    free_c(entries)
    # The type outlives every collection and holds the only reference.
    store_ptr(type_obj, 352, mro)
    return 0


def _set_bases(type_obj) -> int:
    """tp_base and tp_bases, each from the other, and every base ready."""
    root = global_addr("PyBaseObject_Type")
    base = load_ptr(type_obj, 264)  # tp_base
    bases = load_ptr(type_obj, 344)  # tp_bases
    if ptr_is_null(base):
        base = root
        if not ptr_is_null(bases) and py_tuple_len(bases) > 0:
            base = _base_type(bases, 0)
        store_ptr(type_obj, 264, base)
    if ptr_is_null(bases):
        # A static subclass can be the first public use of its base.
        # Publish the base before the tuple takes its first reference.
        if _ready(base) != 0:
            return -1
        bases = py_tuple_new(1)
        if ptr_is_null(bases):
            return -1
        py_tuple_set_item(bases, 0, base)
        store_ptr(type_obj, 344, bases)
    count: int = py_tuple_len(bases)
    index: int = 0
    while index < count:
        entry = _base_type(bases, index)
        if ptr_is_null(entry):
            pcc_capi_raise_type_named(3, cstr("bases must be types; got '"), PyTuple_GetItem(bases, index), cstr("'"))
            return -1
        if _ready(entry) != 0:
            return -1
        index += 1
    return _ready(base)


def _ready(base) -> int:
    if (load_i64(base, 176) & 0x1000) != 0:  # Py_TPFLAGS_READY
        return 0
    if PyType_Ready(base) < 0:
        return -1
    return 0


# --- inherited slots ---------------------------------------------------


def _defined(base, above, offset: int) -> c_ptr:
    """The slot when ``base`` itself defines it (CPython's SLOTDEFINED): one
    ``base`` took from its own base is taken from there instead."""
    value = load_ptr(base, offset)
    if ptr_is_null(value) or ptr_is_null(above):
        return value
    if ptr_eq(load_ptr(above, offset), value):
        return null()
    return value


def _copy_slot(type_obj, base, above, offset: int) -> None:
    if ptr_is_null(load_ptr(type_obj, offset)):
        value = _defined(base, above, offset)
        if not ptr_is_null(value):
            store_ptr(type_obj, offset, value)


def _copy_table(type_obj, base, above, offset: int, size: int) -> None:
    own = load_ptr(type_obj, offset)
    theirs = load_ptr(base, offset)
    if ptr_is_null(own) or ptr_is_null(theirs) or ptr_eq(own, theirs):
        return
    beyond = null()
    if not ptr_is_null(above):
        beyond = load_ptr(above, offset)
    index: int = 0
    while index < size:
        _copy_slot(own, theirs, beyond, index)
        index += 8


def _names_equality(type_obj) -> int:
    """Whether the class body defines __eq__ or __hash__ itself."""
    type_dict = load_ptr(type_obj, 272)  # tp_dict
    if ptr_is_null(type_dict):
        return 0
    if _dict_has(type_dict, cstr("__eq__"), 6) != 0:
        return 1
    return _dict_has(type_dict, cstr("__hash__"), 8)


def _dict_has(type_dict, name, length: int) -> int:
    key = py_str_new(name, length)
    if ptr_is_null(key):
        return 0
    value = py_dict_get(type_dict, key)  # a new reference
    py_decref(key)
    if ptr_is_null(value):
        return 0
    py_decref(value)
    return 1


def _inherit_special(type_obj, base) -> None:
    flags: int = load_i64(type_obj, 176)
    base_flags: int = load_i64(base, 176)
    if (
        (flags & 0x4000) == 0
        and (base_flags & 0x4000) != 0
        and ptr_is_null(load_ptr(type_obj, 192))
        and ptr_is_null(load_ptr(type_obj, 200))
    ):
        # Py_TPFLAGS_HAVE_GC with tp_traverse and tp_clear.
        flags = flags | 0x4000
        store_ptr(type_obj, 192, load_ptr(base, 192))
        store_ptr(type_obj, 200, load_ptr(base, 200))
    # Py_TPFLAGS_*_SUBCLASS.
    store_i64(type_obj, 176, flags | (base_flags & 0xFF000000))
    _copy_size(type_obj, base, 40)  # tp_basicsize
    _copy_size(type_obj, base, 48)  # tp_itemsize
    _copy_size(type_obj, base, 216)  # tp_weaklistoffset
    _copy_size(type_obj, base, 296)  # tp_dictoffset


def _copy_size(type_obj, base, offset: int) -> None:
    if load_i64(type_obj, offset) == 0:
        store_i64(type_obj, offset, load_i64(base, offset))


def _inherit_slots(type_obj, base) -> None:
    above = load_ptr(base, 264)  # tp_base
    _copy_table(type_obj, base, above, 104, 288)  # tp_as_number
    _copy_table(type_obj, base, above, 88, 32)  # tp_as_async
    _copy_table(type_obj, base, above, 112, 80)  # tp_as_sequence
    _copy_table(type_obj, base, above, 120, 24)  # tp_as_mapping
    _copy_table(type_obj, base, above, 168, 16)  # tp_as_buffer
    _copy_slot(type_obj, base, above, 56)  # tp_dealloc
    if ptr_is_null(load_ptr(type_obj, 72)) and ptr_is_null(load_ptr(type_obj, 152)):
        store_ptr(type_obj, 72, load_ptr(base, 72))  # tp_getattr
        store_ptr(type_obj, 152, load_ptr(base, 152))  # tp_getattro
    if ptr_is_null(load_ptr(type_obj, 80)) and ptr_is_null(load_ptr(type_obj, 160)):
        store_ptr(type_obj, 80, load_ptr(base, 80))  # tp_setattr
        store_ptr(type_obj, 160, load_ptr(base, 160))  # tp_setattro
    _copy_slot(type_obj, base, above, 96)  # tp_repr
    if ptr_is_null(load_ptr(type_obj, 136)) and (load_i64(base, 176) & 0x800) != 0:
        # Py_TPFLAGS_HAVE_VECTORCALL goes with an inherited tp_call.
        store_i64(type_obj, 176, load_i64(type_obj, 176) | 0x800)
    _copy_slot(type_obj, base, above, 64)  # tp_vectorcall_offset
    _copy_slot(type_obj, base, above, 136)  # tp_call
    _copy_slot(type_obj, base, above, 144)  # tp_str
    if (
        ptr_is_null(load_ptr(type_obj, 208))
        and ptr_is_null(load_ptr(type_obj, 128))
        and _names_equality(type_obj) == 0
    ):
        store_ptr(type_obj, 208, load_ptr(base, 208))  # tp_richcompare
        store_ptr(type_obj, 128, load_ptr(base, 128))  # tp_hash
    offset: int = 224
    while offset <= 232:  # tp_iter, tp_iternext
        _copy_slot(type_obj, base, above, offset)
        offset += 8
    _copy_slot(type_obj, base, above, 280)  # tp_descr_get
    _copy_slot(type_obj, base, above, 288)  # tp_descr_set
    _copy_slot(type_obj, base, above, 296)  # tp_dictoffset
    _copy_slot(type_obj, base, above, 304)  # tp_init
    _copy_slot(type_obj, base, above, 312)  # tp_alloc
    _copy_slot(type_obj, base, above, 328)  # tp_free
    _copy_slot(type_obj, base, above, 384)  # tp_del
    _copy_slot(type_obj, base, above, 400)  # tp_finalize


def _inherit_table(type_obj, base, offset: int) -> None:
    if ptr_is_null(load_ptr(type_obj, offset)):
        store_ptr(type_obj, offset, load_ptr(base, offset))


@c_abi_typed_export("pcc_capi_type_inherit", "i32", ("ptr",))
def pcc_capi_type_inherit(type_obj) -> int:
    """Complete ``type_obj`` from its bases; -1 with an exception."""
    if _set_bases(type_obj) != 0:
        return -1
    base = load_ptr(type_obj, 264)  # tp_base
    if _set_mro(type_obj) != 0:
        return -1
    if (load_i64(type_obj, 176) & 0x80) != 0:  # DISALLOW_INSTANTIATION
        store_ptr(type_obj, 320, null())  # tp_new
    if pcc_capi_type_fill_dict(type_obj) != 0:
        return -1
    _inherit_new(type_obj, base)
    _inherit_special(type_obj, base)
    mro = load_ptr(type_obj, 352)
    count: int = py_tuple_len(mro)
    index: int = 1
    while index < count:
        _inherit_slots(type_obj, PyTuple_GetItem(mro, index))
        index += 1
    _inherit_table(type_obj, base, 88)  # tp_as_async
    _inherit_table(type_obj, base, 104)  # tp_as_number
    _inherit_table(type_obj, base, 112)  # tp_as_sequence
    _inherit_table(type_obj, base, 120)  # tp_as_mapping
    _inherit_table(type_obj, base, 168)  # tp_as_buffer
    if ptr_is_null(load_ptr(type_obj, 128)):
        # A type with its own comparison and no hash is unhashable.
        store_ptr(type_obj, 128, global_addr("PyObject_HashNotImplemented"))
        type_dict = load_ptr(type_obj, 272)
        if _dict_has(type_dict, cstr("__hash__"), 8) == 0:
            key = py_str_new(cstr("__hash__"), 8)
            if ptr_is_null(key):
                return -1
            py_dict_set(type_dict, key, global_load_ptr("py_None"))
            py_decref(key)
    return 0


def _inherit_new(type_obj, base) -> None:
    if not ptr_is_null(load_ptr(type_obj, 320)) or (load_i64(type_obj, 176) & 0x80) != 0:
        return
    # A static type directly under object is not instantiable from Python.
    if ptr_eq(base, global_addr("PyBaseObject_Type")) and (load_i64(type_obj, 176) & 0x200) == 0:
        store_i64(type_obj, 176, load_i64(type_obj, 176) | 0x80)
    else:
        store_ptr(type_obj, 320, load_ptr(base, 320))


# --- reading the MRO ---------------------------------------------------


def _class_mro_at(type_obj, cls, index: int) -> c_ptr:
    """A pcc class lists its own MRO, object last."""
    classes = load_ptr(cls, 48)  # mro
    last: int = load_i32(cls, 40) - 1  # n_mro
    if not ptr_is_null(classes) and index < last:
        return pcc_capi_class_to_type(load_ptr(classes, index * 8))
    if index == last or (last < 0 and index == 1):
        return global_addr("PyBaseObject_Type")
    return null()


@c_abi_typed_export("pcc_capi_type_mro_at", "ptr", ("ptr", "i64"))
def pcc_capi_type_mro_at(type_obj, index: int) -> c_ptr:
    """BORROW the ``index``-th class of the MRO, or NULL past its end."""
    if ptr_is_null(type_obj) or index < 0:
        return null()
    if index == 0:
        return type_obj
    mro = load_ptr(type_obj, 352)
    if not ptr_is_null(mro):
        if index >= py_tuple_len(mro):
            return null()
        return PyTuple_GetItem(mro, index)
    cls = pcc_capi_class_type_owner(type_obj)
    if not ptr_is_null(cls):
        return _class_mro_at(type_obj, cls, index)
    current = type_obj
    while index > 0 and not ptr_is_null(current):
        current = load_ptr(current, 264)  # tp_base
        index -= 1
    return current


@c_abi_typed_export("pcc_capi_type_derives", "i64", ("ptr", "ptr"))
def pcc_capi_type_derives(type_obj, base) -> int:
    """Whether ``base`` is in the MRO of ``type_obj``."""
    index: int = 0
    while index < 512:
        entry = pcc_capi_type_mro_at(type_obj, index)
        if ptr_is_null(entry):
            return 0
        if ptr_eq(entry, base):
            return 1
        index += 1
    return 0


def _as_class(type_obj) -> c_ptr:
    """The Python value of a type object, as a new reference: the class behind
    a token or a pcc class's type object, a C type itself."""
    if load_i32(type_obj, 8) != PY_TYPE_CLASS and pcc_capi_type_has_class(type_obj) != 0:
        cls = pcc_capi_type_to_class(type_obj)
        if not ptr_is_null(cls):
            return cls
    py_incref(type_obj)
    return type_obj


def _class_tuple(types) -> c_ptr:
    """``types`` itself, as in CPython, where a type answers with its own
    tuple and C code can change that. Each entry becomes its Python value.
    The readers of the tuple ask PyTuple_GetItem, which gives the type back."""
    if ptr_is_null(types) or load_i32(types, 8) != PY_TYPE_TUPLE:
        return null()
    count: int = py_tuple_len(types)
    index: int = 0
    while index < count:
        held = py_tuple_get(types, index)
        if load_i32(held, 8) != PY_TYPE_CLASS:
            entry = _as_class(held)
            if not ptr_eq(entry, held):
                py_tuple_set_item(types, index, entry)
            py_decref(entry)
        py_decref(held)
        index += 1
    py_incref(types)
    return types


@c_abi_typed_export("pcc_capi_type_mro_classes", "ptr", ("ptr",))
def pcc_capi_type_mro_classes(type_obj) -> c_ptr:
    """NEW reference: ``cls.__mro__`` of a C type."""
    return _class_tuple(load_ptr(type_obj, 352))


@c_abi_typed_export("pcc_capi_type_bases_classes", "ptr", ("ptr",))
def pcc_capi_type_bases_classes(type_obj) -> c_ptr:
    """NEW reference: ``cls.__bases__`` of a C type."""
    return _class_tuple(load_ptr(type_obj, 344))


@c_abi_typed_export("pcc_capi_type_base_class", "ptr", ("ptr",))
def pcc_capi_type_base_class(type_obj) -> c_ptr:
    """NEW reference: ``cls.__base__`` of a C type."""
    base = load_ptr(type_obj, 264)
    if ptr_is_null(base):
        return null()
    return _as_class(base)
