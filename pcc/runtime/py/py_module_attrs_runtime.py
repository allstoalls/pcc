"""pcc-Python ownership of native compiled-module attribute storage."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PYINSTANCEOBJECT_CLS_OFFSET, PYINSTANCEOBJECT_FIELDS_OFFSET, PY_TYPE_STR,
    PYOBJECTHEADER_TYPE_TAG_OFFSET, PYSTROBJECT_BYTE_LEN_OFFSET, PYSTROBJECT_DATA_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i64,
    atomic_store_i64,
    cstr,
    define_global_i32,
    define_global_i64,
    define_global_ptr_null,
    free,
    global_addr,
    global_load_ptr,
    global_store_ptr,
    is_tagged_int,
    int_to_ptr,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memset,
    null,
    ptr_is_null,
    ptr_add,
    ptr_eq,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i8,
    store_i64,
    store_ptr,
    strlen,
)


py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_setdefault_slots = extern("py_dict_setdefault_slots", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_dict_name_value_alone = extern("pcc_dict_name_value_alone", (c_ptr, c_ptr, c_int64, c_int64, c_ptr), c_int64)
pcc_dict_place_of_name = extern("pcc_dict_place_of_name", (c_ptr, c_ptr), c_int64)
pcc_dict_value_at_place = extern("pcc_dict_value_at_place", (c_ptr, c_ptr, c_int64), c_ptr)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_dict_len = extern("py_dict_len", (c_ptr,), c_int64)
py_dict_entries_used = extern("py_dict_entries_used", (c_ptr,), c_int64)
py_dict_entry_key_at = extern("py_dict_entry_key_at", (c_ptr, c_int64), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_len = extern("py_obj_len", (c_ptr,), c_int64)
py_obj_getitem_i64 = extern("py_obj_getitem_i64", (c_ptr, c_int64), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_sys_stream_set = extern("py_sys_stream_set", (c_int64, c_ptr), c_void)
pcc_runtime_module_class = extern("pcc_runtime_module_class", (), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_class_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_scheduler_root_register_handle = extern("pcc_gc_scheduler_root_register_handle", (c_ptr,), c_ptr)
pcc_gc_root_copy = extern("pcc_gc_root_copy", (c_ptr, c_ptr), c_int64)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)


define_global_ptr_null("pcc_module_attrs_cache")
define_global_ptr_null("pcc_module_attrs_root_handle")
define_global_i64("pcc_module_attrs_mutex_bits", 0)
# The namespace that py_module_namespace_of_file found last: the frames of a
# traceback often follow one another in one file.
define_global_ptr_null("pcc_module_of_file_last")
# The name-key cache holds one pinned str per distinct name of at most
# _NAME_CACHE_MAX_LENGTH bytes, found by the name's bytes. It was indexed by
# the C string's address in a fixed 4096-slot table; compiled images keep a
# private copy of each name literal per function (one module name appeared
# 274 times in native pcc1), so pcc1 offered tens of thousands of addresses,
# the table filled, and most module global and attribute reads in a Stage2
# codegen worker built, hashed and freed a str per name instead. Entries are
# immutable after publication, never evicted, and each owns one reference to
# its key. The table doubles once half full; see _name_table_grow.
define_global_i64("pcc_threaded_name_key_cache_bits", 0)
# One thread at a time migrates the table to its successor.
define_global_i64("pcc_name_key_table_growing", 0)
# Literal constants and slot indices are initialized in the runtime image
# even for owned C entrypoints, which do not execute this Python module's
# initializer.
_NAME_CACHE_MAX_LENGTH = 256
_NAME_TABLE_INITIAL_CAPACITY = 1024
# Table layout, in pointer-sized words: capacity (a power of two), published
# entries, then the entry slots.
_NAME_TABLE_CAPACITY = 0
_NAME_TABLE_USED = 1
_NAME_TABLE_SLOTS = 2
# A slot a migration closed while empty; entries are aligned allocations.
_NAME_SLOT_MOVED = 1
# Entry layout, in pointer-sized words.
_NAME_CACHE_HASH = 0
_NAME_CACHE_KEY = 1
# A module's namespace dictionary once found under this name (see _module_find).
_NAME_CACHE_MODULE = 2
_NAME_CACHE_ENTRY_SLOTS = 3
define_global_ptr_null("py_func_code_class_cache")

# The public dictionary is the sole lasting owner of imported module objects.
# Namespace dictionaries remain separate: querying this map never imports or
# creates a namespace. Every NEW lookup is published before key cleanup.
define_global_ptr_null("pcc_sys_modules_cache")
define_global_ptr_null("pcc_sys_modules_root_handle")
define_global_i64("pcc_sys_modules_mutex_bits", 0)
_SM_KEY = 0
_SM_VALUE = 1
_SM_CURRENT = 2
_SM_ERROR = 3
_SM_OUTPUT = 4
_SM_CACHE = 5
_SM_COUNT = 6
define_global_i32("pcc_sys_modules_frame_map", _SM_COUNT)


def _sys_modules_key(slots, module_name) -> None:
    store_ptr(slots, _SM_KEY * C_POINTER_SIZE, _module_name_key(module_name))
    if ptr_is_null(load_ptr(slots, _SM_KEY * C_POINTER_SIZE)) and not py_err_occurred():
        py_raise_owned(py_exc_new(19, cstr("sys.modules key allocation failed")))


@c_abi_export("py_sys_modules_owner_drop")
def _sys_modules_drop(slots, index: int) -> None:
    pcc_gc_store_root(ptr_add(slots, index * C_POINTER_SIZE), null())


@c_abi_export("py_sys_modules_owner_finish")
def _sys_modules_finish(slots):
    saved = ptr_add(slots, _SM_ERROR * C_POINTER_SIZE)
    if ptr_is_null(load_ptr(saved, 0)):
        py_tls_exc_swap_slot(saved)
        store_ptr(slots, _SM_ERROR * C_POINTER_SIZE, load_ptr(saved, 0))
    if not ptr_is_null(load_ptr(saved, 0)):
        _sys_modules_drop(slots, _SM_OUTPUT)
    index: int = 0
    while index < _SM_COUNT:
        if index != _SM_ERROR and index != _SM_OUTPUT:
            _sys_modules_drop(slots, index)
        index = index + 1
    py_clear_exception()
    py_tls_exc_swap_slot(saved)
    result = ptr_add(slots, _SM_OUTPUT * C_POINTER_SIZE)
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(result)


def _sys_modules_mutex():
    slot = global_addr("pcc_sys_modules_mutex_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate):
        py_raise_owned(py_exc_new(19, cstr("sys.modules lock allocation failed")))
        return null()
    previous: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if previous != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(previous)
    return candidate


def _sys_modules_cache_slot():
    # The registered physical slot owns the dictionary. Header tokens held by
    # user aliases are temporary and are never the lasting ownership proof.
    slot = global_addr("pcc_sys_modules_cache")
    if not ptr_is_null(pcc_gc_load_ptr(null(), slot)):
        return slot
    mutex = _sys_modules_mutex()
    if ptr_is_null(mutex):
        return null()
    if pcc_mutex_lock(mutex) != 0:
        py_raise_owned(py_exc_new(7, cstr("sys.modules lock failed")))
        return null()
    # Lock acquisition can park; reload the authoritative slot afterward.
    if ptr_is_null(pcc_gc_load_ptr(null(), slot)):
        handle = global_load_ptr("pcc_sys_modules_root_handle")
        if ptr_is_null(handle):
            handle = pcc_gc_scheduler_root_register_handle(slot)
            if ptr_is_null(handle):
                pcc_mutex_unlock(mutex)
                py_raise_owned(py_exc_new(19, cstr("sys.modules root registration failed")))
                return null()
            global_store_ptr("pcc_sys_modules_root_handle", handle)
        global_store_ptr("pcc_sys_modules_cache", py_dict_new())
        value = pcc_gc_load_ptr(null(), slot)
        if ptr_is_null(value):
            pcc_mutex_unlock(mutex)
            if not py_err_occurred():
                py_raise_owned(py_exc_new(19, cstr("sys.modules dictionary allocation failed")))
            return null()
    pcc_mutex_unlock(mutex)
    return slot


def _sys_modules_acquire_cache(slots) -> bool:
    source = _sys_modules_cache_slot()
    if ptr_is_null(source):
        return False
    if pcc_gc_root_copy(ptr_add(slots, _SM_CACHE * C_POINTER_SIZE), source) < 0:
        if not py_err_occurred():
            py_raise_owned(py_exc_new(19, cstr("sys.modules cache copy failed")))
        return False
    return True


@c_abi_export("py_sys_modules")
def py_sys_modules():
    slots = stack_alloc(_SM_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SM_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_modules_frame_map"), slots)
    source = _sys_modules_cache_slot()
    if not ptr_is_null(source):
        if pcc_gc_root_copy(ptr_add(slots, _SM_OUTPUT * C_POINTER_SIZE), source) < 0 and not py_err_occurred():
            py_raise_owned(py_exc_new(19, cstr("sys.modules cache copy failed")))
    return _sys_modules_finish(slots)


@c_abi_export("py_sys_modules_find")
def py_sys_modules_find(module_name):
    slots = stack_alloc(_SM_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SM_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_modules_frame_map"), slots)
    if _sys_modules_acquire_cache(slots):
        _sys_modules_key(slots, module_name)
        if not ptr_is_null(load_ptr(slots, _SM_KEY * C_POINTER_SIZE)):
            store_ptr(slots, _SM_OUTPUT * C_POINTER_SIZE, py_dict_get(load_ptr(slots, _SM_CACHE * C_POINTER_SIZE), load_ptr(slots, _SM_KEY * C_POINTER_SIZE)))
    return _sys_modules_finish(slots)


@c_abi_export("pcc_sys_modules_value_alone")
def pcc_sys_modules_value_alone(name, length: int, h: int, result_slot) -> int:
    """py_sys_modules_import_cached for the only thread, with the name's
    length and hash known: 1 with the NEW module, and otherwise nothing done."""
    modules = global_load_ptr("pcc_sys_modules_cache")
    if ptr_is_null(modules):
        return 0
    if pcc_dict_name_value_alone(modules, name, length, h, result_slot) <= 0:
        return 0
    if ptr_eq(load_ptr(result_slot, 0), global_load_ptr("py_None")):
        # None is not counted: it stays where it is.
        return 0
    return 1


@c_abi_export("py_sys_modules_import_cached")
def py_sys_modules_import_cached(module_name):
    value = py_sys_modules_find(module_name)
    if not ptr_is_null(value) and ptr_eq(value, global_load_ptr("py_None")):
        py_decref(value)
        _sys_modules_none_error(module_name)
        return null()
    return value


def _sys_modules_none_error(module_name) -> None:
    prefix = cstr("import of ")
    suffix = cstr(" halted; None in sys.modules")
    prefix_size: int = strlen(prefix)
    name_size: int = strlen(module_name)
    suffix_size: int = strlen(suffix)
    message = malloc(prefix_size + name_size + suffix_size + 1)
    if ptr_is_null(message):
        py_raise_owned(py_exc_new(19, cstr("module import error allocation failed")))
        return
    memcpy(message, prefix, prefix_size)
    memcpy(ptr_add(message, prefix_size), module_name, name_size)
    memcpy(ptr_add(message, prefix_size + name_size), suffix, suffix_size + 1)
    py_raise_owned(py_exc_new(21, message))
    free(message)


@c_abi_export("py_sys_modules_publish")
def py_sys_modules_publish(module_name, value) -> int:
    # Import callers keep their own owner until this input is copied.
    slots = stack_alloc(_SM_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SM_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_modules_frame_map"), slots)
    py_incref(value)
    store_ptr(slots, _SM_VALUE * C_POINTER_SIZE, value)
    if _sys_modules_acquire_cache(slots):
        _sys_modules_key(slots, module_name)
        if not ptr_is_null(load_ptr(slots, _SM_KEY * C_POINTER_SIZE)):
            py_dict_set(load_ptr(slots, _SM_CACHE * C_POINTER_SIZE), load_ptr(slots, _SM_KEY * C_POINTER_SIZE),
                        load_ptr(slots, _SM_VALUE * C_POINTER_SIZE))
    _sys_modules_finish(slots)
    if py_err_occurred():
        return -1
    return 0


@c_abi_export("py_sys_modules_rollback")
def py_sys_modules_rollback(module_name) -> None:
    # Python removes the failed name even when initialization replaced its
    # cache value. Lookup/deletion errors and replacement finalizers must not
    # replace the initializer's original exception.
    slots = stack_alloc(_SM_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SM_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_modules_frame_map"), slots)
    saved = ptr_add(slots, _SM_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(saved)
    store_ptr(slots, _SM_ERROR * C_POINTER_SIZE, load_ptr(saved, 0))
    if _sys_modules_acquire_cache(slots):
        _sys_modules_key(slots, module_name)
        if not ptr_is_null(load_ptr(slots, _SM_KEY * C_POINTER_SIZE)):
            py_dict_del(load_ptr(slots, _SM_CACHE * C_POINTER_SIZE), load_ptr(slots, _SM_KEY * C_POINTER_SIZE))
    _sys_modules_finish(slots)


@c_abi_export("py_sys_modules_finish_import")
def py_sys_modules_finish_import(module_name, original):
    """Consume one creator reference and return the live entry; the caller keeps its owner."""
    slots = stack_alloc(_SM_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SM_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_modules_frame_map"), slots)
    saved = ptr_add(slots, _SM_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(saved)
    store_ptr(slots, _SM_ERROR * C_POINTER_SIZE, load_ptr(saved, 0))
    store_ptr(slots, _SM_VALUE * C_POINTER_SIZE, original)
    store_ptr(slots, _SM_OUTPUT * C_POINTER_SIZE, py_sys_modules_find(module_name))
    if ptr_is_null(load_ptr(slots, _SM_OUTPUT * C_POINTER_SIZE)) and not py_err_occurred():
        py_raise_owned(py_exc_new(4, module_name))
    if (not py_err_occurred() and ptr_is_null(load_ptr(saved, 0))
            and not ptr_is_null(load_ptr(slots, _SM_OUTPUT * C_POINTER_SIZE))):
        _sys_modules_publish_parent(slots, module_name)
    return _sys_modules_finish(slots)


def _sys_modules_publish_parent(slots, name) -> None:
    split: int = -1
    index: int = 0
    while load_i8(name, index) != 0:
        if load_i8(name, index) == 46:
            split = index
        index = index + 1
    if split < 0:
        return
    parent = malloc(split + 1)
    if ptr_is_null(parent):
        py_raise_owned(py_exc_new(19, cstr("module parent allocation failed")))
        return
    memcpy(parent, name, split)
    store_i8(parent, split, 0)
    store_ptr(slots, _SM_CURRENT * C_POINTER_SIZE, py_sys_modules_find(parent))
    if ptr_is_null(load_ptr(slots, _SM_CURRENT * C_POINTER_SIZE)):
        # The compiled graph can register a dotted provider without a parent
        # initializer (for example an elided compile-time package). A cache
        # miss is not a Python subscription: publish only to an existing
        # parent, preserving any real lookup error already in TLS.
        free(parent)
        return
    free(parent)
    if py_err_occurred():
        return
    status: int = py_obj_setattr(load_ptr(slots, _SM_CURRENT * C_POINTER_SIZE),
                                ptr_add(name, split + 1),
                                load_ptr(slots, _SM_OUTPUT * C_POINTER_SIZE))
    if status != 0 and not py_err_occurred():
        py_raise_owned(py_exc_new(7, cstr("module parent publication failed")))


def _module_name_key(module_name):
    if ptr_is_null(module_name):
        module_name = cstr("")
    return py_str_new(module_name, strlen(module_name))


_memcmp = extern("memcmp", (c_ptr, c_ptr, c_int64), c_int32)
# freestanding_mem_str.pcc_name_bytes_hash: raw i64 word arithmetic.
_name_bytes_hash = extern("pcc_name_bytes_hash", (c_ptr, c_int64), c_int64)


def _key_holds_bytes(key, text, length: int) -> int:
    """Whether str ``key`` holds exactly the ``length`` bytes at ``text``.

    The caller measured ``text`` with strlen. memcmp is the platform C
    library's: a compiled byte loop made every module attribute read pay a
    load, compare and branch per byte of each name.
    """
    if load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET) != length:
        return 0
    if length == 0:
        return 1
    if _memcmp(text, ptr_add(key, PYSTROBJECT_DATA_OFFSET), length) != 0:
        return 0
    return 1


def _name_entry_holds(entry, text, length: int, hash: int) -> int:
    if load_i64(entry, _NAME_CACHE_HASH * C_POINTER_SIZE) != hash:
        return 0
    return _key_holds_bytes(load_ptr(entry, _NAME_CACHE_KEY * C_POINTER_SIZE), text, length)


def _name_table_find(table, text, length: int, hash: int):
    """The entry of ``table`` holding these bytes, or NULL."""
    mask: int = load_i64(table, _NAME_TABLE_CAPACITY * C_POINTER_SIZE) - 1
    index: int = hash & mask
    probe: int = 0
    while probe <= mask:
        current: int = atomic_load_i64(table, (_NAME_TABLE_SLOTS + index) * C_POINTER_SIZE, "acquire")
        if current == 0 or current == _NAME_SLOT_MOVED:
            # Insertion fills the first empty slot of a run: none follows.
            # A closed slot sends the caller to publication, which waits for
            # the successor table.
            return null()
        if _name_entry_holds(int_to_ptr(current), text, length, hash) != 0:
            return int_to_ptr(current)
        index = (index + 1) & mask
        probe = probe + 1
    return null()


def _name_table_new(capacity: int):
    table = malloc((_NAME_TABLE_SLOTS + capacity) * C_POINTER_SIZE)
    if ptr_is_null(table):
        return null()
    memset(table, 0, (_NAME_TABLE_SLOTS + capacity) * C_POINTER_SIZE)
    store_i64(table, _NAME_TABLE_CAPACITY * C_POINTER_SIZE, capacity)
    return table


def _name_table_current():
    """The published table, installing the first one when none is."""
    table_slot = global_addr("pcc_threaded_name_key_cache_bits")
    bits: int = atomic_load_i64(table_slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = _name_table_new(_NAME_TABLE_INITIAL_CAPACITY)
    if ptr_is_null(candidate):
        return null()
    prior: int = atomic_cas_i64(table_slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if prior != 0:
        free(candidate)
        return int_to_ptr(prior)
    return candidate


def _name_table_grow(table):
    """Publish a successor of twice ``table``'s capacity holding its entries.

    One thread migrates at a time; the others keep reading ``table``
    meanwhile. The migration closes each empty slot it passes with
    _NAME_SLOT_MOVED, so an insertion either lands before the migration
    reaches its slot and is copied, or finds the slot closed and waits for
    the successor (_name_table_successor). Each name therefore keeps one
    entry and one key. A replaced table is never freed, since a reader may
    still be probing it; the replaced tables of a run total less than the
    live one.
    """
    claim = global_addr("pcc_name_key_table_growing")
    if atomic_cas_i64(claim, 0, 0, 1, "acq_rel", "acquire") != 0:
        return
    table_slot = global_addr("pcc_threaded_name_key_cache_bits")
    if atomic_load_i64(table_slot, 0, "acquire") == ptr_to_int(table):
        capacity: int = load_i64(table, _NAME_TABLE_CAPACITY * C_POINTER_SIZE)
        successor = _name_table_new(capacity * 2)
        if not ptr_is_null(successor):
            mask: int = capacity * 2 - 1
            used: int = 0
            index: int = 0
            while index < capacity:
                offset: int = (_NAME_TABLE_SLOTS + index) * C_POINTER_SIZE
                current: int = atomic_load_i64(table, offset, "acquire")
                if current == 0:
                    # A successful close returns the empty value: nothing to copy.
                    current = atomic_cas_i64(table, offset, 0, _NAME_SLOT_MOVED, "acq_rel", "acquire")
                if current != 0:
                    slot: int = load_i64(int_to_ptr(current), _NAME_CACHE_HASH * C_POINTER_SIZE) & mask
                    while load_i64(successor, (_NAME_TABLE_SLOTS + slot) * C_POINTER_SIZE) != 0:
                        slot = (slot + 1) & mask
                    store_i64(successor, (_NAME_TABLE_SLOTS + slot) * C_POINTER_SIZE, current)
                    used = used + 1
                index = index + 1
            store_i64(successor, _NAME_TABLE_USED * C_POINTER_SIZE, used)
            atomic_store_i64(table_slot, 0, ptr_to_int(successor), "release")
    atomic_store_i64(claim, 0, 0, "release")


def _name_entry_new(text, length: int, hash: int):
    entry = malloc(_NAME_CACHE_ENTRY_SLOTS * C_POINTER_SIZE)
    if ptr_is_null(entry):
        return null()
    memset(entry, 0, _NAME_CACHE_ENTRY_SLOTS * C_POINTER_SIZE)
    # The entry's reference alone keeps the key. It is no registered root:
    # the collector tracks no str, so each collection would look at every
    # name of the program for nothing. pcc/proof/untracked_root.py.
    fresh = py_str_new(text, length)
    if ptr_is_null(fresh):
        free(entry)
        return null()
    store_ptr(entry, _NAME_CACHE_KEY * C_POINTER_SIZE, fresh)
    store_i64(entry, _NAME_CACHE_HASH * C_POINTER_SIZE, hash)
    return entry


def _name_entry_retire(entry):
    # Only an unpublished entry: no published key can disappear while a
    # caller borrows it.
    py_decref(load_ptr(entry, _NAME_CACHE_KEY * C_POINTER_SIZE))
    free(entry)


def _name_table_successor(table):
    """The table that replaced ``table``, once its migration publishes it."""
    table_slot = global_addr("pcc_threaded_name_key_cache_bits")
    bits: int = atomic_load_i64(table_slot, 0, "acquire")
    while bits == ptr_to_int(table):
        bits = atomic_load_i64(table_slot, 0, "acquire")
    return int_to_ptr(bits)


def _name_entry_publish(entry, text, length: int, hash: int):
    """``entry`` once published, the entry another thread published first
    for the same bytes, or NULL when the current table has no free slot."""
    table = _name_table_current()
    while not ptr_is_null(table):
        mask: int = load_i64(table, _NAME_TABLE_CAPACITY * C_POINTER_SIZE) - 1
        index: int = hash & mask
        probe: int = 0
        closed: int = 0
        while probe <= mask and closed == 0:
            offset: int = (_NAME_TABLE_SLOTS + index) * C_POINTER_SIZE
            current: int = atomic_load_i64(table, offset, "acquire")
            if current == 0:
                current = atomic_cas_i64(table, offset, 0, ptr_to_int(entry), "acq_rel", "acquire")
                if current == 0:
                    used: int = atomic_rmw_i64("add", table, _NAME_TABLE_USED * C_POINTER_SIZE, 1, "acq_rel") + 1
                    if used * 2 > mask + 1:
                        _name_table_grow(table)
                    return entry
            if current == _NAME_SLOT_MOVED:
                closed = 1
            elif _name_entry_holds(int_to_ptr(current), text, length, hash) != 0:
                return int_to_ptr(current)
            else:
                index = (index + 1) & mask
                probe = probe + 1
        if closed == 0:
            return null()
        table = _name_table_successor(table)
    return null()


def _name_entry(text):
    """The cache entry whose pinned key equals the C string ``text``, or NULL.

    NULL means no entry is available: a name longer than
    _NAME_CACHE_MAX_LENGTH bytes, an allocation failure, or a table that
    filled while another thread migrated it. Callers then build a key per
    call. Entries are found by the bytes, never by the address, so a reused
    or rewritten buffer finds the entry of its current bytes.
    """
    length: int = strlen(text)
    if length > _NAME_CACHE_MAX_LENGTH:
        return null()
    hash: int = _name_bytes_hash(text, length)
    bits: int = atomic_load_i64(global_addr("pcc_threaded_name_key_cache_bits"), 0, "acquire")
    if bits != 0:
        found = _name_table_find(int_to_ptr(bits), text, length, hash)
        if not ptr_is_null(found):
            return found
    entry = _name_entry_new(text, length, hash)
    if ptr_is_null(entry):
        return null()
    published = _name_entry_publish(entry, text, length, hash)
    if not ptr_eq(published, entry):
        _name_entry_retire(entry)
    return published


def _cached_name_key(text):
    """A pinned str equal to the C string ``text``, owned by the cache.

    Module and attribute names arrive as C strings, nearly always pooled
    constants. Building a key per lookup allocated, hashed and released one
    str per name, twice per module global read, which was most of
    py_module_attr_get in a pcc1 codegen worker.
    """
    entry = _name_entry(text)
    if ptr_is_null(entry):
        return null()
    return load_ptr(entry, _NAME_CACHE_KEY * C_POINTER_SIZE)


@c_abi_export("pcc_cached_name_key")
def pcc_cached_name_key(text):
    """A borrowed pinned str equal to C string ``text``, or NULL.

    NULL means no cached key is available (a name longer than
    _NAME_CACHE_MAX_LENGTH bytes, an allocation failure or a full table
    during migration); the caller builds its own key as before.
    """
    if ptr_is_null(text):
        return null()
    return _cached_name_key(text)


def _module_attrs_mutex():
    slot = global_addr("pcc_module_attrs_mutex_bits")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0:
        return int_to_ptr(bits)
    candidate = pcc_mutex_new()
    if ptr_is_null(candidate):
        py_raise_owned(py_exc_new(19, cstr("module namespace lock allocation failed")))
        return null()
    previous: int = atomic_cas_i64(slot, 0, 0, ptr_to_int(candidate), "acq_rel", "acquire")
    if previous != 0:
        pcc_mutex_free(candidate)
        return int_to_ptr(previous)
    return candidate


def _module_cache(create: int):
    slot = global_addr("pcc_module_attrs_cache")
    bits: int = atomic_load_i64(slot, 0, "acquire")
    if bits != 0 or create == 0:
        return int_to_ptr(bits)
    # Allocate before taking the publication mutex: dictionary allocation can
    # collect and run callbacks. The registered candidate root owns this
    # unpublished dictionary across lock acquisition.
    slots = stack_alloc(_SM_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SM_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_modules_frame_map"), slots)
    fresh = ptr_add(slots, _SM_VALUE * C_POINTER_SIZE)
    store_ptr(fresh, 0, py_dict_new())
    if not ptr_is_null(load_ptr(fresh, 0)):
        mutex = _module_attrs_mutex()
        if not ptr_is_null(mutex):
            if pcc_mutex_lock(mutex) != 0:
                py_raise_owned(py_exc_new(7, cstr("module namespace lock failed")))
            else:
                bits = atomic_load_i64(slot, 0, "acquire")
                if bits == 0:
                    handle = global_load_ptr("pcc_module_attrs_root_handle")
                    if ptr_is_null(handle):
                        handle = pcc_gc_scheduler_root_register_handle(slot)
                        if not ptr_is_null(handle):
                            global_store_ptr("pcc_module_attrs_root_handle", handle)
                    if not ptr_is_null(handle):
                        bits = ptr_to_int(load_ptr(fresh, 0))
                        atomic_store_i64(slot, 0, bits, "release")
                        store_ptr(fresh, 0, null())
                pcc_mutex_unlock(mutex)
                if bits == 0 and py_err_occurred() == 0:
                    py_raise_owned(py_exc_new(19, cstr("module namespace root registration failed")))
    # Release any losing candidate after unlocking, preserving the exception.
    _sys_modules_finish(slots)
    return int_to_ptr(bits) if py_err_occurred() == 0 else null()


def _module_find(module_name):
    cache = _module_cache(0)
    if ptr_is_null(cache):
        return null()
    if not ptr_is_null(module_name):
        # A namespace is registered once, never replaced or removed, and
        # pinned: the name's cache entry publishes it, and later lookups skip
        # the locked dictionary lookup. Values are still read from it.
        entry = _name_entry(module_name)
        if not ptr_is_null(entry):
            known: int = atomic_load_i64(entry, _NAME_CACHE_MODULE * C_POINTER_SIZE, "acquire")
            if known != 0:
                return int_to_ptr(known)
            attrs = py_dict_get(cache, load_ptr(entry, _NAME_CACHE_KEY * C_POINTER_SIZE))
            if not ptr_is_null(attrs):
                # Publish only while the lookup's retained reference is live.
                # The immutable registry entry owns the dictionary permanently.
                previous: int = atomic_cas_i64(entry, _NAME_CACHE_MODULE * C_POINTER_SIZE,
                                              0, ptr_to_int(attrs), "acq_rel", "acquire")
                py_decref(attrs)
                if previous != 0:
                    return int_to_ptr(previous)
            return attrs
    key = _module_name_key(module_name)
    if ptr_is_null(key):
        return null()
    attrs = py_dict_get(cache, key)
    py_decref(key)
    if not ptr_is_null(attrs):
        # The cache owns the lifetime.  Expose the same borrowed result as the
        # former linked-list node instead of leaking py_dict_get's owned ref.
        py_decref(attrs)
    return attrs


def _module_insert(cache, module_name):
    """NEW reference to the one namespace registered under the exact name."""
    slots = stack_alloc(_SM_COUNT * C_POINTER_SIZE)
    memset(slots, 0, _SM_COUNT * C_POINTER_SIZE)
    pcc_gc_frame_enter(global_addr("pcc_sys_modules_frame_map"), slots)
    cache_slot = ptr_add(slots, _SM_CACHE * C_POINTER_SIZE)
    key_slot = ptr_add(slots, _SM_KEY * C_POINTER_SIZE)
    value_slot = ptr_add(slots, _SM_VALUE * C_POINTER_SIZE)
    result_slot = ptr_add(slots, _SM_OUTPUT * C_POINTER_SIZE)
    pcc_gc_store_root(cache_slot, cache)
    store_ptr(key_slot, 0, _module_name_key(module_name))
    if not ptr_is_null(load_ptr(key_slot, 0)):
        store_ptr(value_slot, 0, py_dict_new())
        if not ptr_is_null(load_ptr(value_slot, 0)):
            # Do not replace a dictionary another caller published. The exact
            # string key and ordinary dict use the setdefault transaction.
            status: int = py_dict_setdefault_slots(cache_slot, key_slot, value_slot, result_slot)
            if status != 0:
                _sys_modules_drop(slots, _SM_OUTPUT)
                if py_err_occurred() == 0:
                    py_raise_owned(py_exc_new(7, cstr("module namespace insertion failed")))
    return _sys_modules_finish(slots)


def _module_ensure(module_name):
    attrs = _module_find(module_name)
    if not ptr_is_null(attrs):
        return attrs
    if py_err_occurred() != 0:
        return null()
    cache = _module_cache(1)
    if ptr_is_null(cache):
        return null()
    attrs = _module_insert(cache, module_name)
    if not ptr_is_null(attrs):
        # Only this temporary owner is dropped; the registry never replaces
        # or removes the winning dictionary.
        py_decref(attrs)
    return attrs


@c_abi_export("py_module_attrs_dict")
def py_module_attrs_dict(module_name, create: int):
    if create != 0:
        return _module_ensure(module_name)
    return _module_find(module_name)


def _file_of_namespace_is(namespace, key, filename) -> int:
    found = py_dict_get(namespace, key)
    if ptr_is_null(found):
        return 0
    same: int = 0
    if is_tagged_int(found) == 0 and load_i32(found, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
        text = py_str_utf8(found)
        if not ptr_is_null(text) and strcmp(text, filename) == 0:
            same = 1
    py_decref(found)
    return same


@c_abi_export("py_module_namespace_of_file")
def py_module_namespace_of_file(filename):
    """The BORROWED namespace of the module whose ``__file__`` is ``filename``
    (a C string), or NULL. Namespaces are pinned."""
    cache = _module_cache(0)
    if ptr_is_null(cache) or ptr_is_null(filename):
        return null()
    key = py_str_new(cstr("__file__"), 8)
    if ptr_is_null(key):
        return null()
    last = global_load_ptr("pcc_module_of_file_last")
    if not ptr_is_null(last) and _file_of_namespace_is(last, key, filename) != 0:
        py_decref(key)
        return last
    result = null()
    entries: int = py_dict_entries_used(cache)
    index: int = 0
    while index < entries and ptr_is_null(result):
        name = py_dict_entry_key_at(cache, index)
        if not ptr_is_null(name):
            namespace = py_dict_get(cache, name)
            py_decref(name)
            if not ptr_is_null(namespace):
                if _file_of_namespace_is(namespace, key, filename) != 0:
                    result = namespace
                    global_store_ptr("pcc_module_of_file_last", namespace)
                py_decref(namespace)
        index = index + 1
    py_decref(key)
    return result


def _sys_stream_number(module_name, attr_name) -> int:
    """0, 1 or 2 for sys.stdin, sys.stdout and sys.stderr, else -1."""
    if ptr_is_null(module_name) or strcmp(module_name, cstr("sys")) != 0:
        return -1
    if strcmp(attr_name, cstr("stdin")) == 0:
        return 0
    if strcmp(attr_name, cstr("stdout")) == 0:
        return 1
    if strcmp(attr_name, cstr("stderr")) == 0:
        return 2
    return -1


def _sys_stream_assign(stream: int, value) -> int:
    # The runtime's own reads and writes follow the name too. It stores the
    # new value back into the module's namespace.
    py_sys_stream_set(stream, value)
    if py_err_occurred() != 0:
        return -1
    return 0


@c_abi_export("py_module_object_stream")
def py_module_object_stream(module, attr_name) -> int:
    """0, 1 or 2 when ``attr_name`` of the instance ``module`` is sys.stdin,
    sys.stdout or sys.stderr, else -1."""
    stream: int = _sys_stream_number(cstr("sys"), attr_name)
    if stream < 0:
        return -1
    out = stack_alloc(C_POINTER_SIZE)
    cls = pcc_runtime_module_class()
    if pcc_class_instance_field_load(module, PYINSTANCEOBJECT_CLS_OFFSET, out) != 0:
        return -1
    matches: int = 1 if ptr_eq(load_ptr(out, 0), cls) else 0
    py_decref(load_ptr(out, 0))
    if matches == 0:
        return -1
    namespace = py_module_attrs_dict(cstr("sys"), 0)
    if ptr_is_null(namespace):
        return -1
    if pcc_class_instance_field_load(module, PYINSTANCEOBJECT_FIELDS_OFFSET, out) != 0:
        return -1
    matches = 1 if ptr_eq(load_ptr(out, 0), namespace) else 0
    py_decref(load_ptr(out, 0))
    return stream if matches != 0 else -1


@c_abi_export("py_module_attr_set")
def py_module_attr_set(module_name, attr_name, value) -> int:
    if ptr_is_null(attr_name) or ptr_is_null(value):
        return -1
    stream: int = _sys_stream_number(module_name, attr_name)
    if stream >= 0 and not ptr_is_null(_module_ensure(module_name)):
        return _sys_stream_assign(stream, value)
    return py_module_attr_store(module_name, attr_name, value)


@c_abi_export("py_module_attr_store")
def py_module_attr_store(module_name, attr_name, value) -> int:
    """Set an entry of a module's namespace, and only that."""
    attrs = _module_ensure(module_name)
    if ptr_is_null(attrs):
        return -1
    cached = _cached_name_key(attr_name)
    if not ptr_is_null(cached):
        # The object that read sites look for (pcc_dict_place_of_name).
        py_dict_set(attrs, cached, value)
        return 0
    key = py_str_new(attr_name, strlen(attr_name))
    if ptr_is_null(key):
        return -1
    py_dict_set(attrs, key, value)
    py_decref(key)
    return 0


@c_abi_export("py_module_attr_get")
def py_module_attr_get(module_name, attr_name):
    if ptr_is_null(attr_name):
        return null()
    attrs = _module_find(module_name)
    if ptr_is_null(attrs):
        return null()
    cached = _cached_name_key(attr_name)
    if not ptr_is_null(cached):
        return py_dict_get(attrs, cached)
    key = py_str_new(attr_name, strlen(attr_name))
    if ptr_is_null(key):
        return null()
    value = py_dict_get(attrs, key)
    py_decref(key)
    return value


# A read site's cell: the namespace dict, the name's pinned key, and where the
# dict had that key: one more than the entry's number, 0 before the first
# look, -1 when it has another str of that name.
_SITE_ATTRS = 0
_SITE_KEY = 1
_SITE_PLACE = 2


@c_abi_export("py_module_attr_get_site")
def py_module_attr_get_site(site, module_name, attr_name):
    """The original ABI only reserves words for the namespace and key."""
    attrs_bits: int = atomic_load_i64(site, _SITE_ATTRS * C_POINTER_SIZE, "acquire")
    if attrs_bits != 0:
        return py_dict_get(int_to_ptr(attrs_bits), load_ptr(site, _SITE_KEY * C_POINTER_SIZE))
    return _resolve_module_attr_site(site, module_name, attr_name)


@c_abi_export("py_module_attr_get_site_indexed")
def py_module_attr_get_site_indexed(site, module_name, attr_name):
    """py_module_attr_get, with the namespace and key resolved once per site.

    ``site`` is a static three-word cell of the reading module, zero until the
    first read that finds both. Each lookup by name hashes the C string's
    bytes, probes the name table and compares the bytes, once for the module
    and once for the attribute: 6.9% of a native pcc1 worker compiling
    class_gen. Both results are fixed for the life of the program: a
    namespace dict is registered once and never replaced or removed, and a
    published name-cache key is never evicted. The value itself is still read
    from the namespace on every call, so rebinding and deletion behave as in
    CPython. A racing first read stores the same two words. The only thread
    of a process also notes where the dict has the key and looks there first.
    """
    if pcc_gc_counts_alone() != 0:
        place: int = load_i64(site, _SITE_PLACE * C_POINTER_SIZE)
        if place > 0:
            # The other two words are there before a place is.
            value = pcc_dict_value_at_place(
                load_ptr(site, _SITE_ATTRS * C_POINTER_SIZE), load_ptr(site, _SITE_KEY * C_POINTER_SIZE), place - 1,
            )
            if not ptr_is_null(value):
                return value
    return _module_attr_of_site(site, module_name, attr_name)


def _module_attr_of_site(site, module_name, attr_name):
    attrs_bits: int = atomic_load_i64(site, _SITE_ATTRS * C_POINTER_SIZE, "acquire")
    if attrs_bits != 0:
        attrs = int_to_ptr(attrs_bits)
        key = load_ptr(site, _SITE_KEY * C_POINTER_SIZE)
        value = py_dict_get(attrs, key)
        if pcc_gc_counts_alone() != 0 and not ptr_is_null(value):
            place: int = load_i64(site, _SITE_PLACE * C_POINTER_SIZE)
            if place >= 0:
                place = pcc_dict_place_of_name(attrs, key)
                store_i64(site, _SITE_PLACE * C_POINTER_SIZE, -1 if place < 0 else place + 1)
        return value
    return _resolve_module_attr_site(site, module_name, attr_name)


def _resolve_module_attr_site(site, module_name, attr_name):
    """Publish the key before the namespace in the common two-word prefix."""
    if ptr_is_null(attr_name):
        return null()
    attrs = _module_find(module_name)
    if ptr_is_null(attrs):
        return null()
    cached = _cached_name_key(attr_name)
    if ptr_is_null(cached):
        # No pinned key (an overlong name, or allocation failure): look the
        # name up per read, as py_module_attr_get does.
        return py_module_attr_get(module_name, attr_name)
    store_ptr(site, _SITE_KEY * C_POINTER_SIZE, cached)
    atomic_store_i64(site, _SITE_ATTRS * C_POINTER_SIZE, ptr_to_int(attrs), "release")
    return py_dict_get(attrs, cached)


def _is_string(value) -> bool:
    if ptr_is_null(value) or is_tagged_int(value):
        return False
    return load_i32(value, 8) == PY_TYPE_STR


def _import_star_name(dest, source_module, source_attrs, name) -> int:
    if not _is_string(name):
        py_raise_owned(py_exc_new(3, cstr("module __all__ must contain only strings")))
        return -1
    value = py_dict_get(source_attrs, name)
    if ptr_is_null(value):
        attr_name = py_str_utf8(name)
        if not ptr_is_null(attr_name):
            value = py_obj_getattr(source_module, attr_name)
    if ptr_is_null(value):
        return -1
    py_dict_set(dest, name, value)
    py_decref(value)
    return 0


@c_abi_export("py_module_import_star")
def py_module_import_star(module_name, source_module) -> int:
    if ptr_is_null(module_name) or ptr_is_null(source_module):
        return -1
    source_attrs = py_obj_getattr(source_module, cstr("__dict__"))
    if ptr_is_null(source_attrs):
        return -1
    dest = _module_ensure(module_name)
    if ptr_is_null(dest):
        py_decref(source_attrs)
        return -1

    all_key = py_str_new(cstr("__all__"), 7)
    if ptr_is_null(all_key):
        py_decref(source_attrs)
        return -1
    all_names = py_dict_get(source_attrs, all_key)
    py_decref(all_key)
    if not ptr_is_null(all_names):
        count: int = py_obj_len(all_names)
        if count < 0:
            py_decref(all_names)
            py_decref(source_attrs)
            return -1
        i: int = 0
        while i < count:
            name = py_obj_getitem_i64(all_names, i)
            if ptr_is_null(name):
                py_decref(all_names)
                py_decref(source_attrs)
                return -1
            rc: int = _import_star_name(dest, source_module, source_attrs, name)
            py_decref(name)
            if rc != 0:
                py_decref(all_names)
                py_decref(source_attrs)
                return -1
            i = i + 1
        py_decref(all_names)
        py_decref(source_attrs)
        return 0

    entries: int = py_dict_entries_used(source_attrs)
    i = 0
    while i < entries:
        name = py_dict_entry_key_at(source_attrs, i)
        if not ptr_is_null(name) and _is_string(name):
            text = py_str_utf8(name)
            if not ptr_is_null(text) and load_i8(text, 0) != 95:
                if _import_star_name(dest, source_module, source_attrs, name) != 0:
                    py_decref(name)
                    py_decref(source_attrs)
                    return -1
        if not ptr_is_null(name):
            py_decref(name)
        i = i + 1
    py_decref(source_attrs)
    return 0


@c_abi_export("py_module_attr_value_or_default")
def py_module_attr_value_or_default(slot, default_value):
    if ptr_is_null(slot):
        return default_value
    value = pcc_gc_load_ptr(null(), slot)
    if ptr_is_null(value):
        return default_value
    if not ptr_is_null(default_value):
        py_decref(default_value)
    return value


@c_abi_export("py_module_attr_del")
def py_module_attr_del(module_name, attr_name) -> int:
    if ptr_is_null(attr_name):
        return -1
    stream: int = _sys_stream_number(module_name, attr_name)
    if stream >= 0:
        return _sys_stream_assign(stream, null())
    return py_module_attr_remove(module_name, attr_name)


@c_abi_export("py_module_attr_remove")
def py_module_attr_remove(module_name, attr_name) -> int:
    """Remove an entry of a module's namespace, and only that."""
    attrs = _module_find(module_name)
    if ptr_is_null(attrs):
        return -1
    key = py_str_new(attr_name, strlen(attr_name))
    if ptr_is_null(key):
        return -1
    rc: int = py_dict_del(attrs, key)
    py_decref(key)
    return rc


@c_abi_export("py_module_attr_len")
def py_module_attr_len(module_name) -> int:
    attrs = _module_find(module_name)
    if ptr_is_null(attrs):
        return 0
    return py_dict_len(attrs)
