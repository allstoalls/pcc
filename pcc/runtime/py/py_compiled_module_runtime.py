"""pcc-Python compiled-module registry and initialization ordering."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PY_FLAG_GC_PINNED,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i64,
    atomic_store_i64,
    calloc,
    call_void_ptr0,
    cstr,
    define_global_ptr_null,
    define_global_i32,
    global_addr,
    stack_alloc,
    memset,
    free,
    global_load_ptr,
    global_store_ptr,
    load_i8,
    load_i32,
    load_i64,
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


py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr
)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
py_module_attrs_dict = extern("py_module_attrs_dict", (c_ptr, c_int64), c_ptr)
py_module_attr_set = extern("py_module_attr_set", (c_ptr, c_ptr, c_ptr), c_int64)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)
py_module_attr_store = extern("py_module_attr_store", (c_ptr, c_ptr, c_ptr), c_int64)
py_sys_modules_find = extern("py_sys_modules_find", (c_ptr,), c_ptr)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)
py_sys_modules_publish = extern("py_sys_modules_publish", (c_ptr, c_ptr), c_int64)
py_sys_modules_rollback = extern("py_sys_modules_rollback", (c_ptr,), c_void)
py_sys_modules_finish_import = extern("py_sys_modules_finish_import", (c_ptr, c_ptr), c_ptr)
py_sys_modules_owner_drop = extern("py_sys_modules_owner_drop", (c_ptr, c_int64), c_void)
py_sys_modules_owner_finish = extern("py_sys_modules_owner_finish", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_instance_setattr = extern("py_instance_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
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
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_str_check = extern("py_str_check", (c_ptr,), c_int64)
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
define_global_ptr_null("pcc_compiled_modules")
define_global_ptr_null("pcc_compiled_module_inits")
define_global_ptr_null("pcc_compiled_import_mutex")
define_global_ptr_null("pcc_compiled_import_changed")
define_global_ptr_null("pcc_compiled_import_waiters")

# The registry is built before the application starts. Initializers, in
# contrast, execute lazily and may overlap on unrelated threads. The two
# extra words belong to this initializer, not to a replaceable sys.modules
# entry. The release store follows publication of the finished namespace.
_INIT_COMPONENT = 20
_INIT_OWNER = 40
_INIT_COMPLETE = 48
_WAITER_ID = 0
_WAITER_MODULE = 8
_WAITER_NEXT = 16

# Both registries used to be plain singly-linked lists walked with a string
# compare per node.  With the pcc closure's 500+ modules that made every
# import and every init lookup O(modules) strcmps, and it was the single
# hottest leaf in a `pcc1 -> pcc2` build.  These bucket arrays turn the same
# lookups into one hash plus (typically) one compare.  The linear `next`
# chains are kept exactly as they were so registration order and any external
# expectations are unchanged; the buckets are a pure index over them.
define_global_ptr_null("pcc_compiled_modules_index")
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


@c_abi_export("pcc_runtime_module_class")
def pcc_runtime_module_class():
    cls = global_load_ptr("pcc_runtime_module_class_cache")
    if not ptr_is_null(cls):
        return cls
    cls = py_class_new_builtin(cstr("module"), null(), 0, null(), 0)
    if not ptr_is_null(cls):
        global_store_ptr("pcc_runtime_module_class_cache", cls)
    return cls


def _cstr_hash_bucket(text) -> int:
    """djb2 over a NUL-terminated name, masked to 512 buckets.

    512 keeps the pcc closure's ~500 modules at roughly one node per bucket.
    """
    value: int = 5381
    index: int = 0
    byte: int = load_i8(text, 0)
    while byte != 0:
        value = ((value * 33) + byte) & 4294967295
        index = index + 1
        byte = load_i8(text, index)
    return value & 511


def _lookup_init_node(name):
    index = global_load_ptr("pcc_compiled_module_inits_index")
    if ptr_is_null(index):
        return null()
    node = load_ptr(ptr_add(index, _cstr_hash_bucket(name) * 8), 0)
    while not ptr_is_null(node):
        if _cstr_equal(load_ptr(node, 0), name):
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

    node = malloc(56)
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
    store_ptr(node, 24, global_load_ptr("pcc_compiled_module_inits"))
    global_store_ptr("pcc_compiled_module_inits", node)
    bucket_slot = ptr_add(index, _cstr_hash_bucket(name_copy) * 8)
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
    current: int = py_virtual_thread_current_identity()
    if current != 0:
        current = 0 - current
    else:
        current = pcc_current_thread_id()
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


def _run_compiled_module_init(name) -> int:
    node = _lookup_init_node(name)
    if ptr_is_null(node):
        return 0
    if load_i32(node, 16) != 0:
        return 0
    store_i32(node, 16, 1)
    call_void_ptr0(load_ptr(node, 8))
    if py_err_occurred() != 0:
        # Generated globals and their initializer guards are per compiled
        # module, not per instance. Retrying partial execution would reuse
        # stale state. Preserve a tombstone until per-instance globals exist.
        store_i32(node, 16, -1)
        return -1
    store_i32(node, 16, 2)
    return 0


def _compiled_module_has_init(name) -> bool:
    if ptr_is_null(name) or load_i8(name, 0) == 0:
        return False
    return not ptr_is_null(_lookup_init_node(name))


def _compiled_module_ensure_parents_into(module_name, slots) -> None:
    if ptr_is_null(module_name):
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


def _lookup_module_node(name):
    index = global_load_ptr("pcc_compiled_modules_index")
    if ptr_is_null(index):
        return null()
    node = load_ptr(ptr_add(index, _cstr_hash_bucket(name) * 8), 0)
    while not ptr_is_null(node):
        if _cstr_equal(load_ptr(node, 0), name):
            return node
        node = load_ptr(node, 24)
    return null()


def _discard_module_node(name, node) -> None:
    # Only the initializing import owns removal. Circular imports have returned
    # their own references, which remain valid after this cache owner is gone.
    mutex = global_load_ptr("pcc_compiled_import_mutex")
    pcc_mutex_lock(mutex)
    index = global_load_ptr("pcc_compiled_modules_index")
    slot = ptr_add(index, _cstr_hash_bucket(name) * 8)
    current = load_ptr(slot, 0)
    while not ptr_is_null(current):
        if _cstr_equal(load_ptr(current, 0), name):
            store_ptr(slot, 0, load_ptr(current, 24))
            break
        slot = ptr_add(current, 24)
        current = load_ptr(slot, 0)
    current = global_load_ptr("pcc_compiled_modules")
    previous = null()
    while not ptr_is_null(current):
        if _cstr_equal(load_ptr(current, 0), name):
            if ptr_is_null(previous):
                global_store_ptr("pcc_compiled_modules", load_ptr(current, 16))
            else:
                store_ptr(previous, 16, load_ptr(current, 16))
            break
        previous = current
        current = load_ptr(current, 16)
    pcc_mutex_unlock(mutex)
    free(load_ptr(node, 0))
    free(node)
    # The caller's registered creator owns cleanup. Raw registry nodes never
    # own a managed reference, and rollback preserves the initializer error.
    py_sys_modules_rollback(name)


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
    pcc_gc_store_ptr(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), ptr_add(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), 24), load_ptr(slots, _MI_TEMP * C_POINTER_SIZE))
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


@c_abi_export("py_main_module_file")
def py_main_module_file():
    """NEW str: the program's source file while its module has not run, or
    None."""
    if ptr_is_null(global_load_ptr("pcc_main_module_code")):
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    file = global_load_ptr("pcc_main_module_file")
    return py_str_new(file, strlen(file))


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


def _create_compiled_module_node(name, slots):
    if _create_module_object(name, name, slots) != 0:
        return null()
    node = malloc(32)
    if ptr_is_null(node):
        return null()
    name_copy = _duplicate_cstr(name)
    if ptr_is_null(name_copy):
        free(node)
        return null()
    store_ptr(node, 0, name_copy)
    store_ptr(node, 8, null())
    mutex = global_load_ptr("pcc_compiled_import_mutex")
    pcc_mutex_lock(mutex)
    index = global_load_ptr("pcc_compiled_modules_index")
    if ptr_is_null(index):
        index = calloc(512, 8)
        if ptr_is_null(index):
            pcc_mutex_unlock(mutex)
            free(name_copy)
            free(node)
            return null()
        global_store_ptr("pcc_compiled_modules_index", index)
    store_ptr(node, 16, global_load_ptr("pcc_compiled_modules"))
    global_store_ptr("pcc_compiled_modules", node)
    bucket_slot = ptr_add(index, _cstr_hash_bucket(name_copy) * 8)
    store_ptr(node, 24, load_ptr(bucket_slot, 0))
    store_ptr(bucket_slot, 0, node)
    pcc_mutex_unlock(mutex)
    if py_sys_modules_publish(name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) != 0:
        _discard_module_node(name, node)
        return null()
    return node


def _failed_imports():
    """The namespace that maps each module whose initializer failed to the
    exception. No module has this name."""
    return cstr("<failed imports>")


def _keep_import_failure(name, slots) -> None:
    """Remember the pending exception of module ``name``, which stays
    pending."""
    error = ptr_add(slots, _MI_ERROR * C_POINTER_SIZE)
    py_tls_exc_swap_slot(error)
    py_module_attr_store(_failed_imports(), name, load_ptr(error, 0))
    if py_err_occurred() != 0:
        # Without memory for it a later import reports the other error.
        py_clear_exception()
    py_tls_exc_swap_slot(error)
    py_sys_modules_owner_drop(slots, _MI_ERROR)


def _raise_already_run(name, state: int, slots) -> None:
    """Import again a module that sys.modules no longer has, whose
    initializer ran. CPython runs its code again; here the globals exist once,
    so that a failed initializer (state -1) can only fail as it did, without
    the traceback and context of the first time."""
    if state < 0:
        error = ptr_add(slots, _MI_ERROR * C_POINTER_SIZE)
        store_ptr(error, 0, py_module_attr_get(_failed_imports(), name))
        if not ptr_is_null(load_ptr(error, 0)):
            none = global_load_ptr("py_None")
            py_obj_setattr(load_ptr(error, 0), cstr("__traceback__"), none)
            py_obj_setattr(load_ptr(error, 0), cstr("__context__"), none)
            if py_err_occurred() == 0:
                py_raise(load_ptr(error, 0))
        py_sys_modules_owner_drop(slots, _MI_ERROR)
        if py_err_occurred() != 0:
            return
    py_raise_owned(py_exc_new(7, cstr(
        "compiled module reinitialization requires per-instance globals after sys.modules deletion"
    )))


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
    init_node = _lookup_init_node(name)
    if load_i32(init_node, 16) != 0:
        _raise_already_run(name, load_i32(init_node, 16), slots)
        return
    if load_i32(init_node, _INIT_COMPONENT) == 0 and py_compiled_module_ensure_parent_packages(name) != 0:
        return

    # A package initializer can import this child itself. Reuse that exact
    # object, including its completed publication, rather than initializing or
    # manufacturing another module when the outer import resumes.
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
        return
    # Parent initialization can import and then delete this child. Recheck
    # the execution owner after that callback before creating any new object.
    init_node = _lookup_init_node(name)
    if load_i32(init_node, 16) != 0:
        _raise_already_run(name, load_i32(init_node, 16), slots)
        return
    node = _create_compiled_module_node(name, slots)
    if ptr_is_null(node):
        return
    if _run_compiled_module_init(name) != 0:
        _keep_import_failure(name, slots)
        _discard_module_node(name, node)
        return
    # Completion consumes its own reference. This frame keeps the creator
    # root until live-entry publication and every callback have completed.
    py_incref(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_finish_import(name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)))


@c_abi_export("py_compiled_module_import_by_name")
def py_compiled_module_import_by_name(name):
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_compiled_module_frame_map"), slots)
    if not ptr_is_null(name) and load_i8(name, 0) != 0:
        node = _lookup_init_node(name)
        if ptr_is_null(node) and _cstr_equal(name, cstr("abc")):
            # The runtime's own module; only Python import statements name it
            # ahead of time.
            if py_compiled_module_register_init(name, global_addr("py_abc_module_init")) == 0:
                node = _lookup_init_node(name)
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
