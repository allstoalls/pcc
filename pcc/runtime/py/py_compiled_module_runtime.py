"""pcc-Python compiled-module registry and initialization ordering."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PY_FLAG_IMMORTAL,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64,
    atomic_load_i64,
    atomic_rmw_i32,
    int_to_ptr,
    ptr_to_int,
    atomic_store_i64,
    calloc,
    call_void_ptr0,
    cstr,
    define_global_ptr_null,
    define_global_i32,
    define_global_i64,
    global_addr,
    stack_alloc,
    memset,
    free,
    global_load_ptr,
    global_store_ptr,
    load_i8,
    load_i32,
    load_i64,
    logical_shift_right_i64,
    load_ptr,
    malloc,
    memcpy,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    strlen,
)


pcc_class_new_cache_candidate = extern(
    "pcc_class_new_cache_candidate", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr
)
pcc_class_publish_cache_candidate = extern("pcc_class_publish_cache_candidate", (c_ptr,), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
py_module_attrs_dict = extern("py_module_attrs_dict", (c_ptr, c_int64), c_ptr)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)
py_module_attr_set = extern("py_module_attr_set", (c_ptr, c_ptr, c_ptr), c_int64)
py_module_attr_store = extern("py_module_attr_store", (c_ptr, c_ptr, c_ptr), c_int64)
py_program_mode = extern("py_program_mode", (), c_int32)
py_program_module = extern("py_program_module", (), c_ptr)
py_sys_modules_find = extern("py_sys_modules_find", (c_ptr,), c_ptr)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)
py_sys_modules_publish = extern("py_sys_modules_publish", (c_ptr, c_ptr), c_int64)
py_sys_modules_rollback = extern("py_sys_modules_rollback", (c_ptr,), c_void)
py_sys_modules_finish_import = extern("py_sys_modules_finish_import", (c_ptr, c_ptr), c_ptr)
py_sys_modules_owner_drop = extern("py_sys_modules_owner_drop", (c_ptr, c_int64), c_void)
py_sys_modules_owner_finish = extern("py_sys_modules_owner_finish", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
pcc_gc_store_field_ptr = extern("pcc_gc_store_field_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_class_instance_field_load = extern("pcc_class_instance_field_load", (c_ptr, c_int64, c_ptr), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_instance_setattr = extern("py_instance_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_weakref_new = extern("py_weakref_new", (c_ptr, c_ptr), c_ptr)
py_weakref_call = extern("py_weakref_call", (c_ptr,), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_update_object = extern("py_dict_update_object", (c_ptr, c_ptr), c_int64)
py_dict_clear = extern("py_dict_clear", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_take_frames = extern("py_exc_take_frames", (c_ptr, c_ptr), c_void)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_with_default = extern("py_obj_getattr_with_default", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
strncmp = extern("strncmp", (c_ptr, c_ptr, c_int64), c_int32)
py_obj_truthy = extern("py_obj_truthy", (c_ptr,), c_int64)
py_isinstance = extern("py_isinstance", (c_ptr, c_ptr), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
_memcmp = extern("memcmp", (c_ptr, c_ptr, c_int64), c_int32)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_name_hash = extern("pcc_name_hash", (c_ptr, c_int64), c_int64)
pcc_class_attr_load_alone = extern("pcc_class_attr_load_alone", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
pcc_sys_modules_value_alone = extern("pcc_sys_modules_value_alone", (c_ptr, c_int64, c_int64, c_ptr), c_int64)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
py_virtual_thread_current_identity = extern("py_virtual_thread_current_identity", (), c_int64)
pcc_mutex_new = extern("pcc_mutex_new", (), c_ptr)
pcc_mutex_free = extern("pcc_mutex_free", (c_ptr,), c_void)
pcc_mutex_lock = extern("pcc_mutex_lock", (c_ptr,), c_int64)
pcc_mutex_unlock = extern("pcc_mutex_unlock", (c_ptr,), c_int64)
pcc_cond_new = extern("pcc_cond_new", (), c_ptr)
pcc_cond_wait = extern("pcc_cond_wait", (c_ptr, c_ptr), c_int64)
pcc_cond_broadcast = extern("pcc_cond_broadcast", (c_ptr,), c_int64)


# Shared with py_sys_modules_owner_*: each published pointer owns one ref.
_MI_TEMP = 0
_MI_CREATOR = 1
_MI_AUX = 2
_MI_ERROR = 3
_MI_OUTPUT = 4
_MI_CACHE = 5
_MI_COUNT = 6
define_global_i32("pcc_compiled_module_frame_map", _MI_COUNT)
define_global_ptr_null("pcc_runtime_module_class_cache")
define_global_i32("pcc_module_class_candidate_frame_map", 1)
define_global_ptr_null("pcc_compiled_module_inits")
define_global_ptr_null("pcc_compiled_import_mutex")
define_global_ptr_null("pcc_compiled_import_changed")
define_global_ptr_null("pcc_compiled_import_waiters")
define_global_i64("pcc_import_system_started", 0)

# The registry is built before the application starts. Initializers, in
# contrast, execute lazily and may overlap on unrelated threads. The two
# extra words belong to this initializer, not to a replaceable sys.modules
# entry. The release store follows publication of the finished namespace.
_INIT_COMPONENT = 20
_INIT_OWNER = 40
_INIT_COMPLETE = 48
# How a second run starts: with the globals as they are (importlib.reload), or
# with none of them (an import after the module left sys.modules). A call that
# only asks for the file runs nothing.
_INIT_AGAIN = 56
_AGAIN_RELOAD = 1
_AGAIN_FRESH = 2
_AGAIN_FILE = 3
_INIT_FILE = 64
# The length of the name and the hash that a str with it has.
_INIT_LENGTH = 72
_INIT_HASH = 80
_INIT_SIZE = 88
_WAITER_ID = 0
_WAITER_MODULE = 8
_WAITER_NEXT = 16

# The registry used to be a plain singly-linked list walked with a string
# compare per node.  With the pcc closure's 500+ modules that made every
# import and every init lookup O(modules) strcmps, and it was the single
# hottest leaf in a `pcc1 -> pcc2` build.  This bucket array turns the same
# lookups into one hash plus (typically) one compare.  The linear `next`
# chain is kept exactly as it was so registration order and any external
# expectations are unchanged; the buckets are a pure index over it.
# The program's module, for a program whose code can start it by itself:
# the name of its namespace, its file, its code and what ``__name__`` is.
define_global_ptr_null("pcc_main_module_storage")
define_global_ptr_null("pcc_main_module_file")
define_global_ptr_null("pcc_main_module_code")
define_global_ptr_null("pcc_main_module_name")
define_global_ptr_null("pcc_compiled_module_inits_index")


def _cstr_equal(left, right) -> bool:
    if ptr_is_null(left) or ptr_is_null(right):
        return ptr_is_null(left) and ptr_is_null(right)
    i: int = 0
    while True:
        a: int = load_i8(left, i) & 255
        b: int = load_i8(right, i) & 255
        if a != b:
            return False
        if a == 0:
            return True
        i = i + 1
    return False


def _duplicate_cstr(value):
    size: int = strlen(value) + 1
    copy = malloc(size)
    if ptr_is_null(copy):
        return null()
    memcpy(copy, value, size)
    return copy


def _raise_no_memory() -> None:
    py_raise_owned(py_exc_new(10, cstr("out of memory")))


def _module_class_publish(candidate_slot):
    cache = global_addr("pcc_runtime_module_class_cache")
    failed: int = 0
    pcc_py_gc_minor_graph_lock()
    if atomic_load_i64(cache, 0, "acquire") == 0:
        cls = load_ptr(candidate_slot, 0)
        if pcc_class_publish_cache_candidate(cls) != 0:
            failed = 1
        else:
            atomic_store_i64(cache, 0, ptr_to_int(cls), "release")
            store_ptr(candidate_slot, 0, null())
    pcc_py_gc_minor_graph_unlock()
    # The loser remained mortal and was never listed or tracked.
    pcc_gc_store_root(candidate_slot, null())
    pcc_gc_frame_leave(candidate_slot)
    if failed != 0:
        _raise_no_memory()
        return null()
    return int_to_ptr(atomic_load_i64(cache, 0, "acquire"))


@c_abi_export("pcc_runtime_module_class")
def pcc_runtime_module_class():
    cls = int_to_ptr(atomic_load_i64(global_addr("pcc_runtime_module_class_cache"), 0, "acquire"))
    if not ptr_is_null(cls):
        return cls
    cls = pcc_class_new_cache_candidate(cstr("module"), null(), 0, null(), 0)
    if ptr_is_null(cls):
        return cls
    candidate_slot = stack_alloc(8)
    store_ptr(candidate_slot, 0, cls)
    pcc_gc_frame_enter(global_addr("pcc_module_class_candidate_frame_map"), candidate_slot)
    return _module_class_publish(candidate_slot)


def _name_bucket(name, length: int) -> int:
    """One of 512 buckets, from the last eight bytes of the name: modules of
    one package share the start, and an import asks this each time.

    512 keeps the pcc closure's ~500 modules at roughly one node per bucket.
    The lookup compares the names, so any choice finds the same node.
    """
    value: int = length
    if length >= 8:
        value = load_i64(name, length - 8)
    else:
        index: int = 0
        while index < length:
            value = value * 256 + (load_i8(name, index) & 255)
            index = index + 1
    return logical_shift_right_i64(value * -7046029254386353131, 55)


def _lookup_init_node(name):
    index = global_load_ptr("pcc_compiled_module_inits_index")
    if ptr_is_null(index) or ptr_is_null(name):
        return null()
    length: int = strlen(name)
    node = load_ptr(ptr_add(index, _name_bucket(name, length) * 8), 0)
    while not ptr_is_null(node):
        if load_i64(node, _INIT_LENGTH) == length and _memcmp(load_ptr(node, 0), name, length) == 0:
            return node
        node = load_ptr(node, 32)
    return null()


@c_abi_export("py_compiled_module_register_init")
def py_compiled_module_register_init(name, init_fn) -> int:
    if ptr_is_null(name) or load_i8(name, 0) == 0 or ptr_is_null(init_fn):
        return -1
    existing = _lookup_init_node(name)
    if not ptr_is_null(existing):
        store_ptr(existing, 8, init_fn)
        return 0

    index = global_load_ptr("pcc_compiled_module_inits_index")
    if ptr_is_null(index):
        index = calloc(512, 8)
        if ptr_is_null(index):
            return -1
        mutex = pcc_mutex_new()
        if ptr_is_null(mutex):
            free(index)
            return -1
        changed = pcc_cond_new()
        if ptr_is_null(changed):
            pcc_mutex_free(mutex)
            free(index)
            return -1
        global_store_ptr("pcc_compiled_import_mutex", mutex)
        global_store_ptr("pcc_compiled_import_changed", changed)
        global_store_ptr("pcc_compiled_module_inits_index", index)

    length: int = strlen(name)
    node = malloc(_INIT_SIZE)
    if ptr_is_null(node):
        return -1
    name_copy = _duplicate_cstr(name)
    if ptr_is_null(name_copy):
        free(node)
        return -1
    store_ptr(node, 0, name_copy)
    store_ptr(node, 8, init_fn)
    store_i32(node, 16, 0)
    store_i32(node, _INIT_COMPONENT, 0)
    store_i64(node, _INIT_OWNER, 0)
    store_i64(node, _INIT_COMPLETE, 0)
    store_i64(node, _INIT_AGAIN, 0)
    store_ptr(node, _INIT_FILE, null())
    store_i64(node, _INIT_LENGTH, length)
    store_i64(node, _INIT_HASH, pcc_name_hash(name_copy, length))
    store_ptr(node, 24, global_load_ptr("pcc_compiled_module_inits"))
    global_store_ptr("pcc_compiled_module_inits", node)
    bucket_slot = ptr_add(index, _name_bucket(name_copy, length) * 8)
    store_ptr(node, 32, load_ptr(bucket_slot, 0))
    store_ptr(bucket_slot, 0, node)
    return 0


@c_abi_export("py_compiled_module_register_component")
def py_compiled_module_register_component(name, init_fn) -> int:
    """Register a module of the pcc package that belongs to the library.

    sys and os import such modules. The packages around them are a program's
    only when the program contains the compiler, whose own initializers import
    sys and os again, so importing a component runs none of them.
    """
    if py_compiled_module_register_init(name, init_fn) != 0:
        return -1
    store_i32(_lookup_init_node(name), _INIT_COMPONENT, 1)
    return 0


def _import_cycle(owner: int, current: int) -> bool:
    """Follow blocked owners under the mutex. A new edge must not close a cycle."""
    while owner != 0:
        if owner == current:
            return True
        entry = global_load_ptr("pcc_compiled_import_waiters")
        while not ptr_is_null(entry) and load_i64(entry, _WAITER_ID) != owner:
            entry = load_ptr(entry, _WAITER_NEXT)
        if ptr_is_null(entry):
            return False
        owner = load_i64(load_ptr(entry, _WAITER_MODULE), _INIT_OWNER)
    return False


def _wait_for_import(node, current: int, mutex) -> int:
    # This stack record is visible only under the mutex while the owner is
    # asleep. Unlink it before returning, including on a failed wait.
    entry = stack_alloc(24)
    store_i64(entry, _WAITER_ID, current)
    store_ptr(entry, _WAITER_MODULE, node)
    store_ptr(entry, _WAITER_NEXT, global_load_ptr("pcc_compiled_import_waiters"))
    global_store_ptr("pcc_compiled_import_waiters", entry)
    status: int = pcc_cond_wait(global_load_ptr("pcc_compiled_import_changed"), mutex)
    head = global_load_ptr("pcc_compiled_import_waiters")
    if load_i64(head, _WAITER_ID) == current:
        global_store_ptr("pcc_compiled_import_waiters", load_ptr(entry, _WAITER_NEXT))
    else:
        while load_i64(load_ptr(head, _WAITER_NEXT), _WAITER_ID) != current:
            head = load_ptr(head, _WAITER_NEXT)
        store_ptr(head, _WAITER_NEXT, load_ptr(entry, _WAITER_NEXT))
    return status


def _claim_import(node) -> int:
    """1 runs the initializer, 0 re-enters, 2 sees a circular import, -1 fails."""
    if ptr_is_null(node) or atomic_load_i64(node, _INIT_COMPLETE, "acquire") != 0:
        return 0
    current: int = _import_identity()
    mutex = global_load_ptr("pcc_compiled_import_mutex")
    if current == 0 or pcc_mutex_lock(mutex) != 0:
        return -1
    status: int = 0
    while atomic_load_i64(node, _INIT_COMPLETE, "acquire") == 0:
        owner: int = load_i64(node, _INIT_OWNER)
        if owner == 0:
            store_i64(node, _INIT_OWNER, current)
            status = 1
            break
        if owner == current:
            break
        if _import_cycle(owner, current):
            status = 2
            break
        if _wait_for_import(node, current, mutex) != 0:
            status = -1
            break
    pcc_mutex_unlock(mutex)
    return status


def _finish_import_claim(node) -> None:
    mutex = global_load_ptr("pcc_compiled_import_mutex")
    pcc_mutex_lock(mutex)
    store_i64(node, _INIT_OWNER, 0)
    if load_i32(node, 16) == 2:
        atomic_store_i64(node, _INIT_COMPLETE, 1, "release")
    pcc_cond_broadcast(global_load_ptr("pcc_compiled_import_changed"))
    pcc_mutex_unlock(mutex)


def _import_identity() -> int:
    current: int = py_virtual_thread_current_identity()
    return 0 - current if current != 0 else pcc_current_thread_id()


@c_abi_export("py_compiled_imports_after_fork")
def py_compiled_imports_after_fork() -> None:
    """In the new process of a fork: an import that another thread was running
    begins again when it is asked for, because that thread is not here."""
    current: int = _import_identity()
    global_store_ptr("pcc_compiled_import_waiters", null())
    node = global_load_ptr("pcc_compiled_module_inits")
    while not ptr_is_null(node):
        if load_i64(node, _INIT_OWNER) != current:
            store_i64(node, _INIT_OWNER, 0)
        node = load_ptr(node, 24)


def _run_compiled_module_init(node, again: int) -> int:
    """Run the module's code: 0, or -1 with its exception. ``again`` is 0
    unless the code ran before."""
    store_i64(node, _INIT_AGAIN, again)
    store_i32(node, 16, 1)
    call_void_ptr0(load_ptr(node, 8))
    if py_err_occurred() != 0:
        store_i32(node, 16, -1)
        return -1
    store_i32(node, 16, 2)
    return 0


@c_abi_export("py_compiled_module_runs_again")
def py_compiled_module_runs_again(name) -> int:
    """What an initializer asks first: 0 when this call is not a second run,
    1 when the globals stay, 2 when they start empty, 3 when the call only
    asks for the module's file."""
    node = _lookup_init_node(name)
    if ptr_is_null(node):
        return 0
    again: int = load_i64(node, _INIT_AGAIN)
    store_i64(node, _INIT_AGAIN, 0)
    return again


@c_abi_export("py_compiled_module_note_file")
def py_compiled_module_note_file(name, file) -> None:
    """An initializer's answer: the module's source file, a C string that
    stays, or NULL for a module without one."""
    store_ptr(_lookup_init_node(name), _INIT_FILE, file)


@c_abi_export("py_linked_module_file")
def py_linked_module_file(name):
    """NEW str, the source file of the linked module ``name``, whose code need
    not have run; None for a module that has none."""
    node = _lookup_init_node(name)
    file = null()
    if not ptr_is_null(node) and not ptr_eq(load_ptr(node, 8), global_addr("py_abc_module_init")):
        if ptr_is_null(load_ptr(node, _INIT_FILE)):
            store_i64(node, _INIT_AGAIN, _AGAIN_FILE)
            call_void_ptr0(load_ptr(node, 8))
        file = load_ptr(node, _INIT_FILE)
    if ptr_is_null(file):
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    return py_str_new(file, strlen(file))


def _compiled_module_has_init(name) -> bool:
    if ptr_is_null(name) or load_i8(name, 0) == 0:
        return False
    return not ptr_is_null(_lookup_init_node(name))


def _compiled_module_ensure_parents_into(module_name, slots) -> None:
    if ptr_is_null(module_name):
        return
    if (_cstr_equal(module_name, cstr("_frozen_importlib"))
            or _cstr_equal(module_name, cstr("_frozen_importlib_external"))):
        # The interpreter runs these two in the order that they need: _imp
        # starts them, whichever of the three a program imports first.
        store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_linked_module_import(cstr("_imp")))
        if not py_err_occurred():
            py_sys_modules_owner_drop(slots, _MI_OUTPUT)
        return
    index: int = 0
    while load_i8(module_name, index) != 0:
        if load_i8(module_name, index) == 46:
            parent = malloc(index + 1)
            if ptr_is_null(parent):
                _raise_no_memory()
                return
            memcpy(parent, module_name, index)
            store_i8(parent, index, 0)
            store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_compiled_module_import_by_name(parent))
            free(parent)
            if py_err_occurred():
                return
            py_sys_modules_owner_drop(slots, _MI_OUTPUT)
        index = index + 1


@c_abi_export("py_compiled_module_ensure_parent_packages")
def py_compiled_module_ensure_parent_packages(module_name) -> int:
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    _compiled_module_ensure_parents_into(module_name, slots)
    py_sys_modules_owner_finish(slots)
    if py_err_occurred():
        return -1
    return 0


def _linked_modules():
    """The namespace that maps each linked module's name to a weak reference
    to the module object whose dictionary is the one its code uses. No module
    has this name."""
    return cstr("<linked modules>")


def _remember_module(name, slots) -> int:
    """Note the module object in the creator slot as the one that has the
    globals of ``name``. 0, or -1 with an exception."""
    aux = ptr_add(slots, _MI_AUX * C_POINTER_SIZE)
    py_sys_modules_owner_drop(slots, _MI_AUX)
    store_ptr(aux, 0, py_weakref_new(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), null()))
    if ptr_is_null(load_ptr(aux, 0)) or py_err_occurred():
        return -1
    if py_module_attr_store(_linked_modules(), name, load_ptr(aux, 0)) != 0 or py_err_occurred():
        return -1
    py_sys_modules_owner_drop(slots, _MI_AUX)
    return 0


def _leave_globals(name, slots) -> int:
    """Empty the globals of ``name`` for a module object that will have them
    next. The one that had them, when a program still holds it, goes on with a
    copy; compiled functions find one dictionary by the module's name, so that
    its functions read the new module's globals. 0, or -1 with an exception."""
    storage = py_module_attrs_dict(name, 1)
    if ptr_is_null(storage) or py_err_occurred() != 0:
        return -1
    aux = ptr_add(slots, _MI_AUX * C_POINTER_SIZE)
    temp = ptr_add(slots, _MI_TEMP * C_POINTER_SIZE)
    py_sys_modules_owner_drop(slots, _MI_AUX)
    store_ptr(aux, 0, py_module_attr_get(_linked_modules(), name))
    if not ptr_is_null(load_ptr(aux, 0)):
        store_ptr(temp, 0, py_weakref_call(load_ptr(aux, 0)))
        former = load_ptr(temp, 0)
        if ptr_is_null(former):
            return -1
        if not ptr_eq(former, global_load_ptr("py_None")):
            # The weak-reference result is rooted by TEMP. Reuse AUX
            # for an owned field snapshot before comparing identities.
            py_sys_modules_owner_drop(slots, _MI_AUX)
            if pcc_class_instance_field_load(former, PYINSTANCEOBJECT_FIELDS_OFFSET, aux) != 0:
                return -1
            same: int = 1 if ptr_eq(load_ptr(aux, 0), storage) else 0
            py_sys_modules_owner_drop(slots, _MI_AUX)
            if same != 0:
                store_ptr(aux, 0, py_dict_new())
                if ptr_is_null(load_ptr(aux, 0)) or py_dict_update_object(load_ptr(aux, 0), storage) != 0:
                    return -1
                pcc_gc_store_field_ptr(load_ptr(temp, 0), ptr_add(load_ptr(temp, 0), PYINSTANCEOBJECT_FIELDS_OFFSET),
                                 load_ptr(aux, 0))
        py_sys_modules_owner_drop(slots, _MI_TEMP)
        py_sys_modules_owner_drop(slots, _MI_AUX)
    py_dict_clear(storage)
    if py_err_occurred():
        return -1
    return 0


def _publish_compiled_module_parent(name, module) -> int:
    split: int = -1
    index: int = 0
    while load_i8(name, index) != 0:
        if load_i8(name, index) == 46:
            split = index
        index = index + 1
    if split < 0:
        return 0
    parent = malloc(split + 1)
    if ptr_is_null(parent):
        _raise_no_memory()
        return -1
    memcpy(parent, name, split)
    store_i8(parent, split, 0)
    # The parent's live namespace is also its module object's dynamic dict.
    # Publish after successful initialization, never from the cached/circular
    # return path, so later user assignments to parent.child are preserved.
    rc: int = py_module_attr_set(parent, ptr_add(name, split + 1), module)
    free(parent)
    if rc != 0 or py_err_occurred() != 0:
        return -1
    return 0


def _create_module_object(storage, name, slots) -> int:
    """Put a NEW module called ``name`` over the namespace ``storage`` into the
    creator slot. 0, or -1 with an exception."""
    # Publish each NEW result before the next call can park. Borrowed
    # namespace/class values become explicit references in the same frame.
    store_ptr(slots, _MI_TEMP * C_POINTER_SIZE, py_module_attrs_dict(storage, 1))
    py_incref(load_ptr(slots, _MI_TEMP * C_POINTER_SIZE))
    if ptr_is_null(load_ptr(slots, _MI_TEMP * C_POINTER_SIZE)) or py_err_occurred():
        return -1
    store_ptr(slots, _MI_AUX * C_POINTER_SIZE, pcc_runtime_module_class())
    py_incref(load_ptr(slots, _MI_AUX * C_POINTER_SIZE))
    if ptr_is_null(load_ptr(slots, _MI_AUX * C_POINTER_SIZE)) or py_err_occurred():
        return -1
    store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, py_instance_new(load_ptr(slots, _MI_AUX * C_POINTER_SIZE)))
    if ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) or py_err_occurred():
        return -1
    pcc_gc_store_field_ptr(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), ptr_add(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), PYINSTANCEOBJECT_FIELDS_OFFSET), load_ptr(slots, _MI_TEMP * C_POINTER_SIZE))
    py_sys_modules_owner_drop(slots, _MI_AUX)
    store_ptr(slots, _MI_AUX * C_POINTER_SIZE, py_str_new(name, strlen(name)))
    if ptr_is_null(load_ptr(slots, _MI_AUX * C_POINTER_SIZE)) or py_err_occurred():
        return -1
    if py_instance_setattr(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), cstr("__name__"), load_ptr(slots, _MI_AUX * C_POINTER_SIZE)) != 0:
        return -1
    return 0


def _publish_main_module(storage, name) -> int:
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    if _create_module_object(storage, name, slots) == 0:
        py_sys_modules_publish(name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))
    py_sys_modules_owner_finish(slots)
    if py_err_occurred():
        return -1
    return 0


@c_abi_export("py_main_module_publish")
def py_main_module_publish(storage) -> int:
    """Make the running program's module ``sys.modules["__main__"]``. Its
    namespace has the name ``storage``. 0, or -1 with an exception."""
    return _publish_main_module(storage, cstr("__main__"))


@c_abi_export("py_main_module_register")
def py_main_module_register(storage, file, code) -> None:
    """Keep the function with the code of the program's module, which
    ``main`` runs unless ``runpy.run_path`` has run it."""
    global_store_ptr("pcc_main_module_storage", storage)
    global_store_ptr("pcc_main_module_file", file)
    global_store_ptr("pcc_main_module_code", code)
    global_store_ptr("pcc_main_module_name", cstr("__main__"))


@c_abi_export("py_main_module_start")
def py_main_module_start() -> int:
    """Run the program's module. 0, or -1 with an exception."""
    code = global_load_ptr("pcc_main_module_code")
    if ptr_is_null(code):
        return 0
    global_store_ptr("pcc_main_module_code", null())
    if _publish_main_module(global_load_ptr("pcc_main_module_storage"), global_load_ptr("pcc_main_module_name")) != 0:
        return -1
    call_void_ptr0(code)
    if py_err_occurred():
        return -1
    return 0


@c_abi_export("py_main_module_name")
def py_main_module_name():
    """NEW str: the ``__name__`` that the program's module runs with."""
    name = global_load_ptr("pcc_main_module_name")
    return py_str_new(name, strlen(name))


def _none():
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


@c_abi_export("py_main_module_file")
def py_main_module_file():
    """NEW str: the program's source file while its module has not run, or
    None."""
    if ptr_is_null(global_load_ptr("pcc_main_module_code")):
        return _none()
    file = global_load_ptr("pcc_main_module_file")
    return py_str_new(file, strlen(file))


@c_abi_export("py_main_module_package")
def py_main_module_package():
    """NEW: the ``__package__`` of the program's module. A str for a module
    that ``-m`` runs, None for a file."""
    name = py_program_module()
    if ptr_is_null(name):
        return _none()
    end: int = strlen(name) - 1
    while end > 0 and load_i8(name, end) != 46:  # "."
        end -= 1
    return py_str_new(name, end if end > 0 else 0)


@c_abi_export("py_main_module_spec_name")
def py_main_module_spec_name():
    """NEW: the ``__spec__.name`` of the program's module, or None for a file,
    whose ``__spec__`` is None."""
    name = py_program_module()
    if ptr_is_null(name):
        return _none()
    return py_str_new(name, strlen(name))


@c_abi_export("py_main_module_describe")
def py_main_module_describe(storage) -> None:
    """Give the program's module its ``__package__`` and ``__spec__``. Only the
    import system can make the spec of a module that ``-m`` runs. The module
    has none until it starts (py_module_import_attribute)."""
    package = py_main_module_package()
    py_module_attr_set(storage, cstr("__package__"), package)
    py_decref(package)
    if ptr_is_null(py_program_module()):
        py_module_attr_set(storage, cstr("__spec__"), global_load_ptr("py_None"))
    else:
        _import_parent_packages(py_program_module())


def _import_parent_packages(name) -> None:
    """Import the packages of the module ``name``, the outermost first, which
    runs their code. An exception stays set."""
    package = _duplicate_cstr(name)
    if ptr_is_null(package):
        _raise_no_memory()
        return
    i: int = 0
    while load_i8(name, i) != 0 and py_err_occurred() == 0:
        if load_i8(name, i) == 46:  # "."
            store_i8(package, i, 0)
            if py_linked_module_state(package) != 0:
                module = py_linked_module_import(package)
                if not ptr_is_null(module):
                    py_decref(module)
            store_i8(package, i, 46)
        i += 1
    free(package)


@c_abi_export("py_main_module_relative_import")
def py_main_module_relative_import(level: int) -> int:
    """A relative import of the program's module starts: 0, or -1 with the
    exception for one that leaves the module's package. An executable that
    started without the pcc command is in the package it was compiled in."""
    name = py_program_module()
    if ptr_is_null(name) and py_program_mode() == 0:
        return 0
    parents: int = 0
    if not ptr_is_null(name):
        i: int = 0
        while load_i8(name, i) != 0:
            if load_i8(name, i) == 46:  # "."
                parents += 1
            i += 1
    if level <= parents:
        return 0
    message = cstr("attempted relative import beyond top-level package")
    if parents == 0:
        message = cstr("attempted relative import with no known parent package")
    py_raise_owned(py_exc_new(20, message))  # PY_EXC_IMPORTERROR
    return -1


@c_abi_export("py_main_module_run")
def py_main_module_run(name):
    """Run the program's module under the name ``name``, a str. A NEW
    reference to its namespace, or NULL with an exception."""
    text = _duplicate_cstr(py_str_utf8(name))
    if ptr_is_null(text):
        _raise_no_memory()
        return null()
    global_store_ptr("pcc_main_module_name", text)  # as long as the program
    if py_main_module_start() != 0:
        return null()
    namespace = py_module_attrs_dict(global_load_ptr("pcc_main_module_storage"), 1)
    py_incref(namespace)
    return namespace


@c_abi_export("py_main_module")
def py_main_module():
    """NEW reference to ``sys.modules["__main__"]``, or NULL with an exception."""
    module = py_sys_modules_import_cached(cstr("__main__"))
    if ptr_is_null(module) and py_err_occurred() == 0:
        py_raise_module_not_found(cstr("__main__"), null())
    return module


def _create_compiled_module(name, slots) -> int:
    """Put a NEW module over the globals of ``name`` into the creator slot and
    into sys.modules. 0, or -1 with an exception."""
    if _create_module_object(name, name, slots) != 0 or _remember_module(name, slots) != 0:
        return -1
    if py_sys_modules_publish(name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) != 0:
        return -1
    return 0


def _compiled_module_import_into(name, slots) -> None:
    if ptr_is_null(name) or load_i8(name, 0) == 0:
        return
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
        return

    # py_module_attrs_dict is create-on-write. Unknown names must not become
    # successful empty modules merely because an attribute table can be made.
    if not _compiled_module_has_init(name):
        return
    node = _lookup_init_node(name)
    if load_i32(node, _INIT_COMPONENT) == 0 and py_compiled_module_ensure_parent_packages(name) != 0:
        return

    # A package initializer can import this child itself. Reuse that exact
    # object, including its completed publication, rather than initializing or
    # manufacturing another module when the outer import resumes.
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
        return
    # The code runs again for a module that sys.modules no longer has, and for
    # one whose code raised, as in CPython.
    again: int = 0
    if load_i32(node, 16) != 0:
        again = _AGAIN_FRESH
        if _leave_globals(name, slots) != 0:
            return
    if _create_compiled_module(name, slots) != 0:
        return
    if _run_compiled_module_init(node, again) != 0:
        py_sys_modules_rollback(name)
        return
    # Completion consumes its own reference. This frame keeps the creator
    # root until live-entry publication and every callback have completed.
    py_incref(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_finish_import(name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)))


def _linked_module_node(name):
    """The initializer node of ``name``, or NULL."""
    node = _lookup_init_node(name)
    if ptr_is_null(node) and _cstr_equal(name, cstr("abc")):
        # The runtime's own module; only Python import statements name it
        # ahead of time.
        if py_compiled_module_register_init(name, global_addr("py_abc_module_init")) == 0:
            node = _lookup_init_node(name)
    return node


def _reopen_import(node) -> None:
    """Let one import at a time run the code of a finished module again."""
    mutex = global_load_ptr("pcc_compiled_import_mutex")
    pcc_mutex_lock(mutex)
    atomic_store_i64(node, _INIT_COMPLETE, 0, "release")
    pcc_mutex_unlock(mutex)


@c_abi_export("py_linked_module_import")
def py_linked_module_import(name):
    """NEW module object of the module ``name`` of this program, which the
    first import runs. NULL without an exception when it has no such module.
    The runtime's own imports use it: no finder sees them."""
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    if not ptr_is_null(name) and load_i8(name, 0) != 0:
        node = _linked_module_node(name)
        if not ptr_is_null(node) and atomic_load_i64(node, _INIT_COMPLETE, "acquire") != 0:
            store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(name))
            if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
                return py_sys_modules_owner_finish(slots)
            _reopen_import(node)
        claim: int = _claim_import(node)
        if claim < 0:
            py_raise_owned(py_exc_new(7, cstr("compiled module import lock failed")))
        elif claim == 2:
            # Like a same-thread cycle, a cross-thread cycle can only use an
            # already published object. Never execute a second initializer.
            store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(name))
        else:
            _compiled_module_import_into(name, slots)
            if claim == 1:
                _finish_import_claim(node)
    return py_sys_modules_owner_finish(slots)


# --- the import system, when the program has one -------------------------------
#
# A program that uses importlib links CPython's import system (_imp.py), which
# starts with the first import of _imp. From then on an import of a module that
# sys.modules does not have asks its finders.

def _import_system():
    """The namespace that keeps the import system's function. No module has
    this name."""
    return cstr("<import system>")


@c_abi_export("py_import_system_start")
def py_import_system_start(find_and_load) -> int:
    """Give later imports to ``find_and_load(name)``. 0, or -1."""
    if py_module_attr_store(_import_system(), cstr("find_and_load"), find_and_load) != 0:
        return -1
    if py_err_occurred() != 0:
        return -1
    atomic_store_i64(global_addr("pcc_import_system_started"), 0, 1, "release")
    return 0


@c_abi_export("py_import_system_started")
def py_import_system_started() -> int:
    return atomic_load_i64(global_addr("pcc_import_system_started"), 0, "acquire")


def _is_initializing(module, slots) -> bool:
    """Whether importlib is still running the module, in this thread or in
    another: its spec says so."""
    aux = ptr_add(slots, _MI_AUX * C_POINTER_SIZE)
    temp = ptr_add(slots, _MI_TEMP * C_POINTER_SIZE)
    running: int = 0
    store_ptr(aux, 0, py_obj_getattr_maybe(module, cstr("__spec__")))
    if not ptr_is_null(load_ptr(aux, 0)) and not ptr_eq(load_ptr(aux, 0), global_load_ptr("py_None")):
        # A spec that importlib never ran has no such attribute.
        store_ptr(temp, 0, py_obj_getattr_with_default(load_ptr(aux, 0), global_load_ptr("py_False"), cstr("_initializing")))
        if not ptr_is_null(load_ptr(temp, 0)):
            running = py_obj_truthy(load_ptr(temp, 0))
            py_sys_modules_owner_drop(slots, _MI_TEMP)
    py_sys_modules_owner_drop(slots, _MI_AUX)
    py_clear_exception()
    return running > 0


def _settled_alone(module) -> bool:
    """That _is_initializing says no, when the records of both attributes can
    tell; False when it has to be asked."""
    spec = pcc_class_attr_load_alone(module, cstr("__spec__"), null(), null())
    if ptr_is_null(spec):
        return False
    settled: bool = ptr_eq(spec, global_load_ptr("py_None"))
    if not settled:
        running = pcc_class_attr_load_alone(spec, cstr("_initializing"), null(), global_load_ptr("py_False"))
        settled = ptr_eq(running, global_load_ptr("py_False"))
        py_decref(running)
    py_decref(spec)
    return settled


def _is_support_module(name) -> bool:
    """Whether the module is part of how pcc compiles a language feature (its
    name starts with ``_pcc_``). CPython has no such import for a finder to see."""
    if ptr_is_null(name):
        return False
    return strncmp(name, cstr("_pcc_"), 5) == 0


@c_abi_export("py_compiled_module_import_by_name")
def py_compiled_module_import_by_name(name):
    """What the statement ``import name`` gives: NEW, or NULL, without an
    exception when nothing finds the module."""
    node = _lookup_init_node(name)
    if (not ptr_is_null(node) and atomic_load_i64(node, _INIT_COMPLETE, "acquire") != 0
            and pcc_gc_counts_alone() != 0):
        # The module has run: its entry of sys.modules is what the import
        # gives below, unless a program removed it or importlib runs it again.
        module_slot = stack_alloc(C_POINTER_SIZE)
        if pcc_sys_modules_value_alone(name, load_i64(node, _INIT_LENGTH), load_i64(node, _INIT_HASH), module_slot) != 0:
            if py_import_system_started() == 0 or _is_support_module(name) or _settled_alone(load_ptr(module_slot, 0)):
                return load_ptr(module_slot, 0)
            py_decref(load_ptr(module_slot, 0))
    if _is_support_module(name):
        return py_linked_module_import(name)
    if py_import_system_started() == 0:
        if not ptr_is_null(node):
            if load_i32(node, _INIT_COMPONENT) == 0 and atomic_load_i64(node, _INIT_COMPLETE, "acquire") == 0:
                # A parent, as importlib, may start the import system, which
                # then imports the module.
                if py_compiled_module_ensure_parent_packages(name) != 0:
                    return null()
    if py_import_system_started() == 0:
        module = py_linked_module_import(name)
        if (not ptr_is_null(module) or py_err_occurred() != 0 or ptr_is_null(name)
                or load_i8(name, 0) == 0 or py_linked_module_state(cstr("_imp")) == 0):
            return module
        # A finder may have the module: this program has them.
        module = py_linked_module_import(cstr("_imp"))
        if ptr_is_null(module):
            return module
        py_decref(module)
        if py_import_system_started() == 0:
            return null()
    node = _lookup_init_node(name)
    if (not ptr_is_null(node) and atomic_load_i64(node, _INIT_COMPLETE, "acquire") == 0
            and load_i64(node, _INIT_OWNER) != 0):
        # An import from before the import system started still runs.
        return py_linked_module_import(name)
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    output = ptr_add(slots, _MI_OUTPUT * C_POINTER_SIZE)
    store_ptr(output, 0, py_sys_modules_import_cached(name))
    if py_err_occurred() == 0 and (ptr_is_null(load_ptr(output, 0)) or _is_initializing(load_ptr(output, 0), slots)):
        py_sys_modules_owner_drop(slots, _MI_OUTPUT)
        store_ptr(slots, _MI_AUX * C_POINTER_SIZE, py_str_new(name, strlen(name)))
        store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, py_module_attr_get(_import_system(), cstr("find_and_load")))
        store_ptr(slots, _MI_TEMP * C_POINTER_SIZE, py_tuple_new(1))
        if (not ptr_is_null(load_ptr(slots, _MI_AUX * C_POINTER_SIZE))
                and not ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))
                and not ptr_is_null(load_ptr(slots, _MI_TEMP * C_POINTER_SIZE))):
            py_tuple_set_item(load_ptr(slots, _MI_TEMP * C_POINTER_SIZE), 0, load_ptr(slots, _MI_AUX * C_POINTER_SIZE))
            store_ptr(output, 0, py_obj_call(
                load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), load_ptr(slots, _MI_TEMP * C_POINTER_SIZE), null()))
    return py_sys_modules_owner_finish(slots)


@c_abi_export("py_linked_module_state")
def py_linked_module_state(name) -> int:
    """Whether the program has the module ``name``: 0 when not, 1 before its
    code ran, 2 after."""
    node = _linked_module_node(name)
    if ptr_is_null(node):
        return 0
    if load_i32(node, 16) == 0:
        return 1
    return 2


@c_abi_export("py_linked_module_names")
def py_linked_module_names():
    """NEW list with the names of the program's modules."""
    names = py_list_new(0)
    node = global_load_ptr("pcc_compiled_module_inits")
    while not ptr_is_null(names) and not ptr_is_null(node):
        name = py_str_new(load_ptr(node, 0), strlen(load_ptr(node, 0)))
        if ptr_is_null(name):
            py_decref(names)
            return null()
        py_list_append(names, name)
        py_decref(name)
        node = load_ptr(node, 24)
    return names


@c_abi_export("py_import_attributes_missing")
def py_import_attributes_missing(name) -> int:
    """A module has no attribute ``name``. 1 when the import system, which
    had not started, now gave the modules theirs; 0 otherwise, or with an
    exception."""
    if strcmp(name, cstr("__spec__")) != 0 and strcmp(name, cstr("__loader__")) != 0:
        return 0
    if py_linked_module_state(cstr("_imp")) != 1:
        return 0
    module = py_linked_module_import(cstr("_imp"))
    if ptr_is_null(module):
        return 0
    py_decref(module)
    return 1


@c_abi_export("py_module_import_attribute")
def py_module_import_attribute(module_name, name):
    """The global ``name`` of a module, ``__spec__`` or ``__loader__``: NEW."""
    value = py_module_attr_get(module_name, name)
    if ptr_is_null(value) and py_err_occurred() == 0 and py_import_attributes_missing(name) != 0:
        value = py_module_attr_get(module_name, name)
    if ptr_is_null(value) and py_err_occurred() == 0:
        parts = stack_alloc(3 * C_POINTER_SIZE)
        store_ptr(parts, 0, cstr("name '"))
        store_ptr(parts, C_POINTER_SIZE, name)
        store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' is not defined"))
        message = _joined_text(parts, 3)
        py_raise_owned(py_exc_new(10, message))  # PY_EXC_NAMEERROR
        free(message)
    return value


@c_abi_export("py_linked_module_exec")
def py_linked_module_exec(name, module, reload: int) -> int:
    """Run the code of the linked module ``name`` with the dictionary of
    ``module`` for its globals: 0, or -1 with an exception. Without ``reload``
    nothing runs for a module object that has the globals of a first run."""
    node = _linked_module_node(name)
    if ptr_is_null(node):
        py_raise_module_not_found(name, null())
        return -1
    if py_isinstance(module, pcc_runtime_module_class()) == 0:
        py_raise_owned(py_exc_new(3, cstr("a linked module's code needs a module object")))
        return -1
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    creator = ptr_add(slots, _MI_CREATOR * C_POINTER_SIZE)
    py_incref(module)
    store_ptr(creator, 0, module)
    status: int = 0
    again: int = 0
    storage = py_module_attrs_dict(name, 1)
    temp = ptr_add(slots, _MI_TEMP * C_POINTER_SIZE)
    if ptr_is_null(storage) or py_err_occurred() != 0:
        py_sys_modules_owner_finish(slots)
        return -1
    if pcc_class_instance_field_load(load_ptr(creator, 0), PYINSTANCEOBJECT_FIELDS_OFFSET, temp) != 0:
        py_sys_modules_owner_finish(slots)
        return -1
    same: int = 1 if ptr_eq(load_ptr(temp, 0), storage) else 0
    py_sys_modules_owner_drop(slots, _MI_TEMP)
    if same != 0:
        if load_i32(node, 16) != 0:
            again = _AGAIN_RELOAD
            if reload == 0:
                status = 1
    else:
        if load_i32(node, 16) != 0:
            again = _AGAIN_FRESH
        status = _leave_globals(name, slots)
        if status == 0:
            status = _take_globals(name, slots)
    if status == 0:
        status = _run_compiled_module_init(node, again)
    if status == 0:
        atomic_store_i64(node, _INIT_COMPLETE, 1, "release")
    py_sys_modules_owner_finish(slots)
    if status > 0:
        return 0
    return status


def _take_globals(name, slots) -> int:
    """Give the module object in the creator slot the globals of ``name``,
    with what its own dictionary has. 0, or -1 with an exception."""
    creator = ptr_add(slots, _MI_CREATOR * C_POINTER_SIZE)
    temp = ptr_add(slots, _MI_TEMP * C_POINTER_SIZE)
    storage = py_module_attrs_dict(name, 1)
    if ptr_is_null(storage) or py_err_occurred() != 0:
        return -1
    # The receiver stays in CREATOR, the displaced dictionary in TEMP.
    # Retain the current field while holding the same stripe as the scanner.
    if pcc_class_instance_field_load(load_ptr(creator, 0), PYINSTANCEOBJECT_FIELDS_OFFSET, temp) != 0:
        return -1
    if not ptr_is_null(load_ptr(temp, 0)):
        if py_dict_update_object(storage, load_ptr(temp, 0)) != 0:
            return -1
    pcc_gc_store_field_ptr(load_ptr(creator, 0), ptr_add(load_ptr(creator, 0), PYINSTANCEOBJECT_FIELDS_OFFSET), storage)
    py_sys_modules_owner_drop(slots, _MI_TEMP)
    return _remember_module(name, slots)


@c_abi_export("py_linked_module_new")
def py_linked_module_new(name):
    """A NEW module object that has the globals of the linked module ``name``
    before its code runs. None when another object has them."""
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    node = _linked_module_node(name)
    free_globals: int = 0
    if not ptr_is_null(node) and load_i32(node, 16) == 0:
        aux = ptr_add(slots, _MI_AUX * C_POINTER_SIZE)
        temp = ptr_add(slots, _MI_TEMP * C_POINTER_SIZE)
        store_ptr(aux, 0, py_module_attr_get(_linked_modules(), name))
        if not ptr_is_null(load_ptr(aux, 0)):
            store_ptr(temp, 0, py_weakref_call(load_ptr(aux, 0)))
        if ptr_is_null(load_ptr(temp, 0)) or ptr_eq(load_ptr(temp, 0), global_load_ptr("py_None")):
            free_globals = 1
        py_sys_modules_owner_drop(slots, _MI_AUX)
        py_sys_modules_owner_drop(slots, _MI_TEMP)
    output = ptr_add(slots, _MI_OUTPUT * C_POINTER_SIZE)
    if free_globals != 0:
        if _create_module_object(name, name, slots) == 0 and _remember_module(name, slots) == 0:
            store_ptr(output, 0, pcc_gc_take_slot(ptr_add(slots, _MI_CREATOR * C_POINTER_SIZE)))
    elif py_err_occurred() == 0:
        store_ptr(output, 0, global_load_ptr("py_None"))
        py_incref(load_ptr(output, 0))
    return py_sys_modules_owner_finish(slots)


def _cannot_import_name_message(module_name, name, location) -> c_ptr:
    """``cannot import name '<name>' from '<module_name>' (<location>)`` in
    a malloc buffer."""
    parts = stack_alloc(7 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("cannot import name '"))
    store_ptr(parts, C_POINTER_SIZE, name)
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("' from '"))
    store_ptr(parts, 3 * C_POINTER_SIZE, module_name)
    store_ptr(parts, 4 * C_POINTER_SIZE, cstr("' ("))
    store_ptr(parts, 5 * C_POINTER_SIZE, location)
    store_ptr(parts, 6 * C_POINTER_SIZE, cstr(")"))
    return _joined_text(parts, 7)


def _joined_text(parts, count: int) -> c_ptr:
    """malloc'd text of the ``count`` C strings in ``parts``; NULL without memory."""
    total: int = 0
    index: int = 0
    while index < count:
        total = total + strlen(load_ptr(parts, index * C_POINTER_SIZE))
        index = index + 1
    message = malloc(total + 1)
    if ptr_is_null(message):
        return null()
    at: int = 0
    index = 0
    while index < count:
        part = load_ptr(parts, index * C_POINTER_SIZE)
        length: int = strlen(part)
        memcpy(ptr_add(message, at), part, length)
        at = at + length
        index = index + 1
    store_i8(message, at, 0)
    return message


@c_abi_export("py_raise_module_not_found")
def py_raise_module_not_found(name, parent) -> None:
    """Raise ModuleNotFoundError for the module ``name``, a C string.
    ``parent`` is NULL, or the module that would hold it and is not a
    package."""
    parts = stack_alloc(6 * C_POINTER_SIZE)
    store_ptr(parts, 0, cstr("No module named '"))
    store_ptr(parts, C_POINTER_SIZE, name)
    store_ptr(parts, 2 * C_POINTER_SIZE, cstr("'"))
    count: int = 3
    if not ptr_is_null(parent):
        store_ptr(parts, 3 * C_POINTER_SIZE, cstr("; '"))
        store_ptr(parts, 4 * C_POINTER_SIZE, parent)
        store_ptr(parts, 5 * C_POINTER_SIZE, cstr("' is not a package"))
        count = 6
    message = _joined_text(parts, count)
    if ptr_is_null(message):
        py_raise_owned(py_exc_new(19, cstr("out of memory importing module")))
        return
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, py_exc_new(21, message))
    free(message)
    raised = null()
    if not ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)):
        if _import_error_attribute(slots, cstr("name"), name) == 0:
            raised = pcc_gc_take_slot(ptr_add(slots, _MI_CREATOR * C_POINTER_SIZE))
    index: int = 0
    while index < _MI_COUNT:
        py_sys_modules_owner_drop(slots, index)
        index = index + 1
    pcc_gc_frame_leave(slots)
    if not ptr_is_null(raised):
        py_raise_owned(raised)


@c_abi_export("py_import_error_name")
def py_import_error_name(name) -> None:
    """Give the pending ImportError the ``name`` of the module it is about,
    or the pending NameError the ``name`` that has no value."""
    if py_err_occurred() == 0:
        return
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    py_tls_exc_swap_slot(ptr_add(slots, _MI_CREATOR * C_POINTER_SIZE))
    if _import_error_attribute(slots, cstr("name"), name) == 0:
        py_tls_exc_swap_slot(ptr_add(slots, _MI_CREATOR * C_POINTER_SIZE))
    index: int = 0
    while index < _MI_COUNT:
        py_sys_modules_owner_drop(slots, index)
        index = index + 1
    pcc_gc_frame_leave(slots)


@c_abi_export("py_import_from_error")
def py_import_from_error(module, module_name, name) -> None:
    """Make a failed ``from <module_name> import <name>`` an ImportError.

    CPython's IMPORT_FROM turns the AttributeError of a name the module does
    not have into ``ImportError: cannot import name ...``, which an
    ``except ImportError`` around an optional import catches (protobuf's
    api_implementation imports google.protobuf.internal._api_implementation
    that way).  Any other pending exception is left as it is.  As CPython's,
    the message ends with ``module``'s file, or ``unknown location`` when it
    has none, the ImportError carries ``name``, ``path`` and ``name_from``,
    and it keeps the frames the lookup's error recorded. ``module`` is
    rooted by the caller; ``module_name`` and ``name`` are C strings.
    """
    if py_err_occurred() == 0:
        return
    attribute_error = py_exc_builtin_class(6)  # PY_EXC_ATTRIBUTEERROR
    if ptr_is_null(attribute_error):
        return
    if py_exc_matches(py_current_exception(), attribute_error) == 0:
        return
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    # The AttributeError moves from the thread state to slot _MI_ERROR, so
    # the lookups below run with no exception pending.
    py_tls_exc_swap_slot(ptr_add(slots, _MI_ERROR * C_POINTER_SIZE))
    _import_from_error_into(module, module_name, name, slots)
    raised = null()
    if py_err_occurred() == 0:
        raised = pcc_gc_take_slot(ptr_add(slots, _MI_CREATOR * C_POINTER_SIZE))
        if ptr_is_null(raised):
            # No ImportError could be made: the AttributeError stays.
            py_tls_exc_swap_slot(ptr_add(slots, _MI_ERROR * C_POINTER_SIZE))
    index: int = 0
    while index < _MI_COUNT:
        py_sys_modules_owner_drop(slots, index)
        index = index + 1
    pcc_gc_frame_leave(slots)
    if not ptr_is_null(raised):
        py_raise_owned(raised)


def _import_from_error_into(module, module_name, name, slots) -> None:
    """Build the ImportError in slot _MI_CREATOR (path in _MI_TEMP, values
    in _MI_AUX); an error raised on the way is left pending."""
    if not ptr_is_null(module):
        store_ptr(slots, _MI_TEMP * C_POINTER_SIZE, py_obj_getattr_maybe(module, cstr("__file__")))
        found = load_ptr(slots, _MI_TEMP * C_POINTER_SIZE)
        if ptr_is_null(found) or py_str_check(found) == 0:
            # No usable __file__ (a builtin module has none): unknown location.
            py_clear_exception()
            py_sys_modules_owner_drop(slots, _MI_TEMP)
    path = load_ptr(slots, _MI_TEMP * C_POINTER_SIZE)
    location = cstr("unknown location")
    if not ptr_is_null(path):
        location = py_str_utf8(path)
    message = _cannot_import_name_message(module_name, name, location)
    if ptr_is_null(message):
        store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, py_exc_new(20, cstr("cannot import name")))  # PY_EXC_IMPORTERROR
    else:
        store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, py_exc_new(20, message))  # PY_EXC_IMPORTERROR
        free(message)
    if ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)):
        return
    py_exc_take_frames(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), load_ptr(slots, _MI_ERROR * C_POINTER_SIZE))
    if _import_error_attribute(slots, cstr("name"), module_name) != 0:
        return
    if _import_error_attribute(slots, cstr("name_from"), name) != 0:
        return
    if not ptr_is_null(path):
        py_obj_setattr(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), cstr("path"), path)


def _import_error_attribute(slots, attribute, text) -> int:
    """Set attribute ``attribute`` of the ImportError in slot _MI_CREATOR
    to the str of C string ``text``; -1 with the error set when it fails."""
    store_ptr(slots, _MI_AUX * C_POINTER_SIZE, py_str_new(text, strlen(text)))
    value = load_ptr(slots, _MI_AUX * C_POINTER_SIZE)
    if ptr_is_null(value):
        return -1
    if py_obj_setattr(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), attribute, value) != 0:
        return -1
    py_sys_modules_owner_drop(slots, _MI_AUX)
    return 0
