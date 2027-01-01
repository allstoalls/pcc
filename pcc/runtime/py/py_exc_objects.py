"""pcc-Python runtime ported from the removed C file py_exc_objects.c.

Exception-object construction, accessor, and deallocation. Handles:
    py_exc_alloc, py_exc_new, py_exc_new_with_class,
    py_exc_set_cause, py_exc_set_context, py_exc_get_message,
    py_dealloc_exc

PyExceptionObject layout (from py_internal.h):
    offset  0   PyObjectHeader    (i64 refcount + i32 tag + i32 flags = 16 bytes)
    offset 16   exc_class         (ptr)
    offset 24   message           (ptr)
    offset 32   cause             (ptr)
    offset 40   context           (ptr)
    offset 48   traceback         (ptr)
    offset 56   n_frames          (i32)
    offset 60   cap_frames        (i32)
    offset 64   dict              (ptr, NULL until first used)
    offset 72   members           (ptr, NULL until a keyword member is set;
                                   StopIteration's value and SystemExit's
                                   code live here directly. Exception groups store
                                   a private tuple of their three fields here.)
    offset 80   tb_head           (ptr, the traceback chain built from the
                                   materialized records, NULL until read)
    total size: 88 bytes

Each 40-byte frame record is {func, file, source, line i32, flags i32,
carets i64}.
Flag bit 0: the three strings are the record's own malloc'd copies (a
record rebuilt from an assigned traceback); bit 1: tb_head's chain holds
an entry for the record; bit 2: the entry is a link that py_exc_trace_source
made, a tuple (frame, instruction, tb_head below).

Public object type tags come from the generated ``py_abi_constants`` module.
The private exception-table code used here is ``PY_EXC_EXCEPTION``.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYCLASSOBJECT_INSTANCE_SIZE_OFFSET,
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_N_FIELDS_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYINSTANCEOBJECT_FIELDS_OFFSET,
    PY_TYPE_INSTANCE,
    PY_TYPE_USER_CLASS_START,
    PY_TYPE_NONE,
    PY_FLAG_EXC_SUPPRESS_CONTEXT,
    PY_FLAG_EXC_UNICODE_PAYLOAD,
    PY_FLAG_EXC_OS_PAYLOAD,
    PY_FLAG_EXC_ARGS_TUPLE,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_EXC,
    PY_TYPE_INT,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_STR,
    PY_TYPE_LIST,
    PY_TYPE_TUPLE,
)
from pcc.extern import extern, c_abi_export, c_int32, c_ptr, c_int64, c_void
from pcc.unsafe import (
    atomic_load_i32,
    atomic_rmw_i32,
    ptr_to_int,
    cstr,
    define_global_i32,
    free,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i8,
    load_ptr,
    malloc,
    memset,
    null,
    ptr_add,
    ptr_is_null,
    ptr_eq,
    stack_alloc,
    store_i32,
    store_i8,
    store_i64,
    store_ptr,
    strlen,
    target_sys_platform,
)

py_incref            = extern("py_incref",            (c_ptr,),                    c_void)
py_decref            = extern("py_decref",            (c_ptr,),                    c_void)
py_str_new           = extern("py_str_new",           (c_ptr, c_int64),            c_ptr)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,),                  c_ptr)
py_exc_builtin_class_if_made = extern("py_exc_builtin_class_if_made", (c_int64,), c_ptr)
py_exc_traceback_object = extern("py_exc_traceback_object", (c_ptr,), c_ptr)
py_exc_set_traceback = extern("py_exc_set_traceback", (c_ptr, c_ptr), c_int64)
py_cleanup_one_root_preserving_exception = extern(
    "py_cleanup_one_root_preserving_exception", (c_ptr,), c_void
)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
pcc_gc_alloc         = extern("pcc_gc_alloc",         (c_int64, c_int32, c_int32), c_ptr)
pcc_gc_load_ptr      = extern("pcc_gc_load_ptr",      (c_ptr, c_ptr), c_ptr)
py_gc_track = extern("py_gc_track", (c_ptr,), c_void)
pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)
pcc_gc_publish_initialized = extern(
    "pcc_gc_publish_initialized", (c_ptr,), c_void
)
pcc_gc_store_ptr     = extern("pcc_gc_store_ptr",     (c_ptr, c_ptr, c_ptr), c_void)
pcc_gc_free_object_memory = extern("pcc_gc_free_object_memory", (c_ptr,), c_void)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_gc_frame_leave = extern("pcc_gc_frame_leave", (c_ptr,), c_void)
pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)
pcc_gc_take_slot = extern("pcc_gc_take_slot", (c_ptr,), c_ptr)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)
define_global_i32("pcc_exc_construct_borrowed_frame_map", -2)
define_global_i32("pcc_exc_construct_owned_frame_map", 2)
define_global_i32("pcc_exc_state_owned_frame_map", 1)
define_global_i32("pcc_exc_group_borrowed_map", -2)
define_global_i32("pcc_exc_group_inputs_map", -3)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_exception_new_args = extern("py_exception_new_args", (c_ptr, c_ptr), c_ptr)
pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
pcc_capi_exception_state_slot = extern("pcc_capi_exception_state_slot", (c_ptr,), c_ptr)
pcc_gc_store_ptr_plan_init = extern("pcc_gc_store_ptr_plan_init", (c_ptr, c_ptr, c_int64), c_void)
pcc_gc_store_ptr_plan_commit_locked = extern("pcc_gc_store_ptr_plan_commit_locked", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
pcc_gc_store_ptr_plan_finish = extern("pcc_gc_store_ptr_plan_finish", (c_ptr,), c_void)
pcc_diagnostics_runtime_log_event_code = extern(
    "pcc_diagnostics_runtime_log_event_code", (c_int32, c_int32, c_int64, c_int64, c_ptr), c_void,
)


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT       # PY_TYPE_INT
    return load_i32(obj, 8)


def _exc_store_constructed_slot(owned, values, value_offset: int, field_offset: int) -> None:
    # Fresh construction slots contain NULL/None, so this store has no user
    # destructor tail. Reload both operands under the normal graph lease;
    # a callee's implicit poll cannot invalidate the raw field address.
    # In container mode the exception is still this thread's alone and an
    # object a running thread names never moves, so the store needs no
    # graph lock (every raise of every thread queued on it).
    graph_locked: int = 0
    if load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0:
        graph_locked = 1
        pcc_py_gc_minor_graph_lock()
    e = pcc_gc_load_ptr(null(), owned)
    value = pcc_gc_load_ptr(null(), ptr_add(values, value_offset))
    pcc_gc_store_ptr(e, ptr_add(e, field_offset), value)
    if graph_locked != 0:
        pcc_py_gc_minor_graph_unlock()


def _exc_construct_body(borrowed, owned, msg) -> int:
    if ptr_is_null(pcc_gc_load_ptr(null(), borrowed)):
        cls = py_exc_builtin_class(1)
        store_ptr(borrowed, 0, cls)
        if ptr_is_null(cls):
            return 0
    e = pcc_gc_alloc(88, PY_TYPE_EXC, 0)   # sizeof(PyExceptionObject)
    store_ptr(owned, 0, e)
    if ptr_is_null(e):
        return 0
    # Header is initialized by pcc_gc_alloc; clear the payload tail.
    memset(ptr_add(e, 16), 0, 72)
    store_i64(e, 0, 1)
    store_i32(e, 8, PY_TYPE_EXC)
    _exc_store_constructed_slot(owned, borrowed, 0, 16)
    if not ptr_is_null(msg):
        n: int = strlen(msg)
        s = py_str_new(msg, n)
        store_ptr(owned, 8, s)
        if ptr_is_null(s):
            return 0
    else:
        # NULL means no positional argument. py_None and the empty string
        # are real supplied arguments and must remain distinguishable.
        store_ptr(owned, 8, null())
    _exc_store_constructed_slot(owned, owned, 8, 24)
    return 1


def _exc_new_alone(cls, value):
    """NEW exception object of the builtin class ``cls`` with the argument
    ``value``, or NULL without memory, while no other thread can run. The
    caller keeps both. Nobody else has the object before it is complete, so
    its cells are plain stores, and the log is off (pcc_publish_counts_alone).
    pcc/proof/class_making.py."""
    # sizeof(PyExceptionObject), with its header and zeros in the cells
    e = pcc_gc_alloc(88, PY_TYPE_EXC, 0)
    if ptr_is_null(e):
        return null()
    py_incref(cls)
    store_ptr(e, 16, cls)
    py_incref(value)
    store_ptr(e, 24, value)
    py_gc_track(e)
    return e


def _exc_construct_finish(borrowed, owned, complete: int, log_code: int, log_tag: int):
    if complete != 0:
        pcc_diagnostics_runtime_log_event_code(6, 1, 12, 0, pcc_gc_load_ptr(null(), owned))
    if log_code == 2:
        pcc_diagnostics_runtime_log_event_code(6, 2, log_tag, 0, pcc_gc_load_ptr(null(), owned))
    elif log_code == 8:
        pcc_diagnostics_runtime_log_event_code(6, 8, log_tag, 0, pcc_gc_load_ptr(null(), owned))
    elif log_code == 9:
        pcc_diagnostics_runtime_log_event_code(6, 9, log_tag, 0, pcc_gc_load_ptr(null(), owned))
    if complete != 0:
        # The class/message cells have been initialized. Publish the cycle
        # collector membership before the owned constructor result escapes.
        # A later cause/context/dict/traceback store may create a cycle.
        pcc_gc_publish_initialized(pcc_gc_load_ptr(null(), owned))
        py_gc_track(pcc_gc_load_ptr(null(), owned))
    pcc_gc_store_root(ptr_add(owned, 8), null())
    if complete == 0:
        pcc_gc_store_root(owned, null())
    pcc_gc_frame_leave(owned)
    pcc_gc_frame_leave(borrowed)
    if complete == 0:
        return null()
    return pcc_gc_take_slot(owned)


@c_abi_export("py_exc_alloc")
def py_exc_alloc(cls, msg):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, cls)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_borrowed_frame_map"), borrowed)
    owned = stack_alloc(16)
    memset(owned, 0, 16)
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_owned_frame_map"), owned)
    complete: int = _exc_construct_body(borrowed, owned, msg)
    return _exc_construct_finish(borrowed, owned, complete, 0, 0)


@c_abi_export("py_exc_new")
def py_exc_new(type_tag: int, msg):
    if pcc_gc_counts_alone() != 0:
        builtin = py_exc_builtin_class(type_tag)
        if ptr_is_null(builtin) == 0:
            text = null()
            if ptr_is_null(msg) == 0:
                text = py_str_new(msg, strlen(msg))
                if ptr_is_null(text) != 0:
                    return null()
            made = _exc_new_alone(builtin, text)
            if ptr_is_null(text) == 0:
                py_decref(text)
            return made
    borrowed = stack_alloc(16)
    memset(borrowed, 0, 16)
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_borrowed_frame_map"), borrowed)
    owned = stack_alloc(16)
    memset(owned, 0, 16)
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_owned_frame_map"), owned)
    cls = py_exc_builtin_class(type_tag)
    store_ptr(borrowed, 0, cls)
    complete: int = 0
    if ptr_is_null(cls) == 0:
        complete = _exc_construct_body(borrowed, owned, msg)
    return _exc_construct_finish(borrowed, owned, complete, 2, type_tag)


@c_abi_export("py_exc_new_with_value")
def py_exc_new_with_value(type_tag: int, value):
    if pcc_gc_counts_alone() != 0:
        builtin = py_exc_builtin_class(type_tag)
        if ptr_is_null(builtin) == 0:
            return _exc_new_alone(builtin, value)
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, null())
    store_ptr(borrowed, 8, value)
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_borrowed_frame_map"), borrowed)
    owned = stack_alloc(16)
    memset(owned, 0, 16)
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_owned_frame_map"), owned)
    cls = py_exc_builtin_class(type_tag)
    store_ptr(borrowed, 0, cls)
    complete: int = 0
    if ptr_is_null(cls) == 0:
        complete = _exc_construct_body(borrowed, owned, null())
    if complete != 0:
        _exc_store_constructed_slot(owned, borrowed, 8, 24)
    return _exc_construct_finish(borrowed, owned, complete, 8, type_tag)


@c_abi_export("py_exc_new_with_class")
def py_exc_new_with_class(cls, msg):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, cls)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_borrowed_frame_map"), borrowed)
    owned = stack_alloc(16)
    memset(owned, 0, 16)
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_owned_frame_map"), owned)
    current = pcc_gc_load_ptr(null(), borrowed)
    tag: int = 0
    if ptr_is_null(current) == 0 and is_tagged_int(current) == 0:
        tag = load_i32(current, 8)
    log_code: int = 9
    if tag != PY_TYPE_CLASS:
        store_ptr(borrowed, 0, null())
        log_code = 0
    complete: int = _exc_construct_body(borrowed, owned, msg)
    return _exc_construct_finish(borrowed, owned, complete, log_code, tag)


# ---- BaseException state of user exception instances ---------------------
#
# An instance of a class deriving from a builtin exception keeps the
# BaseException state CPython keeps in PyBaseExceptionObject (cause,
# context, the suppress flag, the traceback records) in a native exception
# object of its own, held in the instance's appended payload owner (py_class
# gives such classes that slot). Every reader and writer of that state goes
# through py_exc_state, which answers a builtin exception object with itself.


def _exc_state_owner(obj):
    """The payload owner slot of instance ``obj``, or NULL."""
    if ptr_is_null(obj) != 0 or is_tagged_int(obj) != 0:
        return null()
    tag: int = load_i32(obj, 8)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return null()
    if tag >= PY_TYPE_CEXT_TAG_BASE:
        return pcc_capi_exception_state_slot(obj)
    cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    if ptr_is_null(cls) != 0:
        return null()
    n_fields: int = load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)
    if n_fields < 0:
        n_fields = 0
    offset: int = PYINSTANCEOBJECT_FIELDS_OFFSET + (n_fields + 1) * C_POINTER_SIZE
    if load_i32(cls, PYCLASSOBJECT_INSTANCE_SIZE_OFFSET) < offset + C_POINTER_SIZE:
        return null()
    return ptr_add(obj, offset)


def _exc_class_derives(cls) -> int:
    # 1 if BaseException is in ``cls``'s MRO (a str or int payload owner
    # never holds exception state).
    base = py_exc_builtin_class(0)  # PY_EXC_BASE
    if ptr_is_null(base) != 0 or ptr_is_null(cls) != 0:
        return 0
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < n_mro:
        if ptr_eq(pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE)), base) != 0:
            return 1
        index = index + 1
    return 0


@c_abi_export("py_exc_state")
def py_exc_state(exc):
    """The native exception object holding ``exc``'s BaseException state,
    borrowed: ``exc`` itself for a builtin exception object, the state
    object of an instance of a BaseException subclass, else NULL. It never
    allocates, so a caller may use it under the graph lock."""
    if ptr_is_null(exc) != 0 or is_tagged_int(exc) != 0:
        return null()
    if load_i32(exc, 8) == PY_TYPE_EXC:
        return exc
    owner = _exc_state_owner(exc)
    if ptr_is_null(owner) != 0:
        return null()
    state = pcc_gc_load_ptr(exc, owner)
    if ptr_is_null(state) != 0 or is_tagged_int(state) != 0:
        return null()
    if load_i32(state, 8) != PY_TYPE_EXC:
        return null()
    return state


@c_abi_export("py_exc_state_ensure_slot")
def py_exc_state_ensure_slot(slot) -> int:
    """Give the BaseException-derived instance in the registered root
    ``slot`` its state object when it has none. 0 when ``slot`` holds an
    exception with state, 1 for any other object, -1 with an exception set
    when the allocation failed."""
    exc = pcc_gc_load_ptr(null(), slot)
    if ptr_is_null(exc) != 0 or is_tagged_int(exc) != 0:
        return 1
    if ptr_is_null(py_exc_state(exc)) == 0:
        return 0
    owner = _exc_state_owner(exc)
    if ptr_is_null(owner) != 0:
        return 1
    if ptr_is_null(pcc_gc_load_ptr(exc, owner)) == 0:
        return 1
    if (load_i32(exc, 8) < PY_TYPE_CEXT_TAG_BASE
            and _exc_class_derives(pcc_gc_load_ptr(exc, ptr_add(exc, PYINSTANCEOBJECT_CLS_OFFSET))) == 0):
        return 1
    owned = stack_alloc(C_POINTER_SIZE)
    store_ptr(owned, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_exc_state_owned_frame_map"), owned)
    store_ptr(owned, 0, py_exc_new_with_class(py_exc_builtin_class(0), null()))
    rc: int = -1
    if ptr_is_null(load_ptr(owned, 0)) == 0:
        # The slot was empty, so the store releases nothing; another thread
        # that gave the instance its state first keeps its own.
        graph_locked: int = 0
        if load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0:
            graph_locked = 1
            pcc_py_gc_minor_graph_lock()
        exc = pcc_gc_load_ptr(null(), slot)
        owner = _exc_state_owner(exc)
        if ptr_is_null(pcc_gc_load_ptr(exc, owner)) != 0:
            pcc_gc_store_ptr(exc, owner, pcc_gc_load_ptr(null(), owned))
        if graph_locked != 0:
            pcc_py_gc_minor_graph_unlock()
        rc = 0
    pcc_gc_store_root(owned, null())
    pcc_gc_frame_leave(owned)
    return rc


@c_abi_export("pcc_exception_new_kept")
def _exception_new_kept(cls, value, several: int):
    """NEW instance of the program's exception class ``cls``, or NULL.

    As BaseException.__new__ it keeps the positional arguments: NULL for none,
    the argument itself for one, and their tuple with ``several``. The caller
    keeps both operands, and ``cls`` has the cell for the state that
    py_exc_state_ensure_slot fills.
    """
    slots = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(slots, C_POINTER_SIZE, null())
    store_ptr(slots, 0, py_instance_new(cls))
    if ptr_is_null(load_ptr(slots, 0)) != 0:
        return null()
    pcc_gc_frame_enter(global_addr("pcc_exc_construct_owned_frame_map"), slots)
    store_ptr(slots, C_POINTER_SIZE, py_exc_new_with_value(0, value))
    state = load_ptr(slots, C_POINTER_SIZE)
    owner = _exc_state_owner(load_ptr(slots, 0))
    if ptr_is_null(state) != 0 or ptr_is_null(owner) != 0:
        py_runtime_error_if_unset(cstr("exception construction"), cstr("no place for the exception state"))
        pcc_gc_store_root(slots, null())
    elif pcc_gc_counts_alone() != 0 and ptr_is_null(load_ptr(owner, 0)) != 0:
        # Nobody else has the instance, and its cell is empty: the reference
        # goes there from the root.
        if several != 0:
            store_i32(state, 12, load_i32(state, 12) | PY_FLAG_EXC_ARGS_TUPLE)
        store_ptr(owner, 0, state)
        store_ptr(slots, C_POINTER_SIZE, null())
    else:
        if several != 0:
            atomic_rmw_i32("or", state, 12, PY_FLAG_EXC_ARGS_TUPLE, "relaxed")
        _exc_store_constructed_slot(slots, slots, C_POINTER_SIZE, ptr_to_int(owner) - ptr_to_int(load_ptr(slots, 0)))
    pcc_gc_store_root(ptr_add(slots, C_POINTER_SIZE), null())
    pcc_gc_frame_leave(slots)
    return pcc_gc_take_slot(slots)


@c_abi_export("pcc_exception_keep")
def _exception_keep(exc, value, several: int) -> int:
    """BaseException.__init__ of ``exc``, an instance of a program's class,
    with ``value`` and ``several`` as in _exception_new_kept: 0, or 1 with
    nothing done when ``exc`` has no such state or a record in it keeps the
    arguments. The caller keeps both operands. The cell and the bit change
    together, as in py_exc_set_args."""
    state = py_exc_state(exc)
    if ptr_is_null(state) != 0 or ptr_eq(state, exc) != 0:
        return 1
    kept: int = PY_FLAG_EXC_ARGS_TUPLE if several != 0 else 0
    if pcc_gc_counts_alone() != 0:
        flags: int = load_i32(state, 12)
        if (flags & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)) != 0:
            return 1
        old = load_ptr(state, 24)
        if ptr_eq(old, value) != 0 and (flags & PY_FLAG_EXC_ARGS_TUPLE) == kept:
            return 0
        py_incref(value)
        store_ptr(state, 24, value)
        store_i32(state, 12, (flags & ~PY_FLAG_EXC_ARGS_TUPLE) | kept)
        # Its finalizer sees the new arguments.
        py_decref(old)
        return 0
    plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(plan, null(), pcc_gc_backend())
    status: int = 1
    pcc_py_gc_minor_graph_lock()
    if (load_i32(state, 12) & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)) == 0:
        pcc_gc_store_ptr_plan_commit_locked(plan, state, ptr_add(state, 24), value)
        if kept != 0:
            atomic_rmw_i32("or", state, 12, PY_FLAG_EXC_ARGS_TUPLE, "relaxed")
        else:
            atomic_rmw_i32("and", state, 12, ~PY_FLAG_EXC_ARGS_TUPLE, "relaxed")
        status = 0
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(plan)
    return status


@c_abi_export("py_exc_dict")
def py_exc_dict(exc, create: int):
    """The instance dict of builtin exception object ``exc``, a NEW
    reference. CPython's PyBaseExceptionObject has one: every attribute but
    its members lives there, add_note's __notes__ included. With ``create``
    it is made on first use; otherwise, and for any other object, NULL
    without an exception when there is none."""
    return _exc_dict_slot(exc, 64, create)


@c_abi_export("py_exc_members")
def py_exc_members(exc, create: int):
    """The keyword members of builtin exception object ``exc`` that are set
    (ImportError's name, path, name_from and msg, AttributeError's name and
    obj, NameError's name), as a dict, a NEW reference. CPython keeps them
    in member slots outside the instance dict; a member that is not set
    reads as None. ``create`` as for py_exc_dict."""
    return _exc_dict_slot(exc, 72, create)


def _exc_dict_slot(exc, offset: int, create: int):
    if ptr_is_null(exc) != 0 or is_tagged_int(exc) != 0 or _type_of(exc) != PY_TYPE_EXC:
        return null()
    current = pcc_gc_load_ptr(exc, ptr_add(exc, offset))
    if ptr_is_null(current) == 0 or create == 0:
        if ptr_is_null(current) == 0:
            py_incref(current)
        return current
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, exc)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(C_POINTER_SIZE)
    store_ptr(owned, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_exc_state_owned_frame_map"), owned)
    store_ptr(owned, 0, py_dict_new())
    result = null()
    if ptr_is_null(load_ptr(owned, 0)) == 0:
        # The slot was empty, so the store releases nothing; another thread
        # that made the dict first keeps its own.
        graph_locked: int = 0
        if load_i32(global_addr("pcc_gc_list_container_mode"), 0) == 0:
            graph_locked = 1
            pcc_py_gc_minor_graph_lock()
        exc = pcc_gc_load_ptr(null(), borrowed)
        if ptr_is_null(pcc_gc_load_ptr(exc, ptr_add(exc, offset))) != 0:
            pcc_gc_store_ptr(exc, ptr_add(exc, offset), pcc_gc_load_ptr(null(), owned))
        result = pcc_gc_load_ptr(exc, ptr_add(exc, offset))
        py_incref(result)
        if graph_locked != 0:
            pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_root(owned, null())
    pcc_gc_frame_leave(owned)
    pcc_gc_frame_leave(borrowed)
    return result


@c_abi_export("py_exc_replace_dict")
def py_exc_replace_dict(exc, attrs) -> None:
    """Make the dict ``attrs`` builtin exception object ``exc``'s instance
    dict (``e.__dict__ = d``); the old one is released. A retaining
    store, as py_exc_set_cause's: releasing the old dict can run
    finalizers, so no lock is held around it."""
    pcc_gc_store_ptr(exc, ptr_add(exc, 64), attrs)


@c_abi_export("py_exc_set_cause")
def py_exc_set_cause(exc, cause) -> None:
    if ptr_is_null(exc):
        return
    state = py_exc_state(exc)
    if ptr_is_null(state):
        return
    # Explicit cause assignment suppresses implicit context even for None.
    # Atomic bit operations leave concurrent collector flags unchanged.
    atomic_rmw_i32("or", state, 12, PY_FLAG_EXC_SUPPRESS_CONTEXT, "relaxed")
    pcc_gc_store_ptr(state, ptr_add(state, 32), cause)      # ->cause
    pcc_diagnostics_runtime_log_event_code(6, 5, 0 if ptr_is_null(cause) else 1, 0, exc)


@c_abi_export("py_exc_set_context")
def py_exc_set_context(exc, context) -> None:
    if ptr_is_null(exc):
        return
    state = py_exc_state(exc)
    if ptr_is_null(state):
        return
    pcc_gc_store_ptr(state, ptr_add(state, 40), context)      # ->context
    pcc_diagnostics_runtime_log_event_code(6, 6, 0 if ptr_is_null(context) else 1, 0, exc)


@c_abi_export("py_exc_set_implicit_context_slots")
def py_exc_set_implicit_context_slots(exception_slot, context_slot) -> None:
    """Overwrite implicit context, breaking only links that would make a cycle.

    The caller keeps both slots in the shared root/frame contract. Traverse
    under the graph lease, then finish displaced-owner decrefs outside it so
    finalizers remain free to allocate, collect and resurrect. The slow cursor
    terminates even a pre-existing user-created context cycle (CPython's rule).
    Explicit cause and suppression fields are never changed here.
    """
    if ptr_is_null(exception_slot) or ptr_is_null(context_slot):
        return
    # No exception is being handled (a raise outside an except block): there
    # is no context to set or cycle to break. The caller's slot is its own
    # root, and NULL is NULL through any forwarding.
    raw_context = load_ptr(context_slot, 0)
    if ptr_is_null(raw_context) != 0:
        return
    backend: int = pcc_gc_backend()
    sever = stack_alloc(128)
    replace = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(sever, null(), backend)
    pcc_gc_store_ptr_plan_init(replace, null(), backend)
    pcc_py_gc_minor_graph_lock()
    exc = pcc_gc_load_ptr(null(), exception_slot)
    context = pcc_gc_load_ptr(null(), context_slot)
    if ptr_is_null(exc) == 0 and ptr_is_null(context) == 0 and ptr_eq(exc, context) == 0:
        exc_state = py_exc_state(exc)
        if ptr_is_null(exc_state) == 0:
            # The chain links exceptions, builtin objects and instances
            # alike; each link lives in the state object of its holder.
            current = context
            slow = context
            advance_slow: int = 0
            while ptr_is_null(current) == 0:
                current_state = py_exc_state(current)
                if ptr_is_null(current_state):
                    break
                following = pcc_gc_load_ptr(current_state, ptr_add(current_state, 40))
                if ptr_is_null(following):
                    break
                if ptr_eq(following, exc):
                    pcc_gc_store_ptr_plan_commit_locked(sever, current_state, ptr_add(current_state, 40), null())
                    break
                current = following
                if ptr_eq(current, slow):
                    break
                if advance_slow != 0:
                    slow_state = py_exc_state(slow)
                    if ptr_is_null(slow_state) == 0:
                        slow = pcc_gc_load_ptr(slow_state, ptr_add(slow_state, 40))
                advance_slow = 0 if advance_slow != 0 else 1
            pcc_gc_store_ptr_plan_commit_locked(replace, exc_state, ptr_add(exc_state, 40), context)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(sever)
    pcc_gc_store_ptr_plan_finish(replace)


@c_abi_export("py_exc_get_message")
def py_exc_get_message(exc):
    if ptr_is_null(exc):
        return null()
    if _type_of(exc) != PY_TYPE_EXC:
        return null()
    # The discriminator and its mutable slot must be read under one lease.
    # This remains a BORROWED API: callers still must keep its argument alive
    # and synchronize concurrent argument mutation while using the result.
    return _exc_primary_argument(exc)


@c_abi_export("py_stop_iteration_value")
def py_stop_iteration_value(exc):
    """``exc.value`` of a StopIteration, BORROWED from it; NULL reads as None.
    It never allocates, so a caller may use it under the graph lock."""
    state = py_exc_state(exc)
    if ptr_is_null(state):
        return null()
    value = pcc_gc_load_ptr(state, ptr_add(state, 72))
    if ptr_is_null(value) and ptr_eq(state, exc):
        # A builtin exception object: its __init__ takes the first argument.
        return _exc_primary_argument(exc)
    return value


@c_abi_export("py_exc_get_cause")
def py_exc_get_cause(exc):
    if ptr_is_null(exc):
        return null()
    exc = py_exc_state(exc)
    if ptr_is_null(exc):
        return null()
    cause = pcc_gc_load_ptr(exc, ptr_add(exc, 32))
    if ptr_is_null(cause):
        cause = global_load_ptr("py_None")
    py_incref(cause)
    return cause


@c_abi_export("py_exc_get_context")
def py_exc_get_context(exc):
    if ptr_is_null(exc):
        return null()
    exc = py_exc_state(exc)
    if ptr_is_null(exc):
        return null()
    context = pcc_gc_load_ptr(exc, ptr_add(exc, 40))
    if ptr_is_null(context):
        context = global_load_ptr("py_None")
    py_incref(context)
    return context


@c_abi_export("py_exc_group_copy_metadata")
def py_exc_group_copy_metadata(source, derived) -> None:
    """Copy the BaseException state of a group after its derive hook.

    The traceback and chain are builtin state, independent of attribute
    overrides. Notes still go through normal attribute access in the caller.
    A hook may return an existing group. Replacing any of its old fields can
    run a finalizer, so reload both groups between stores and keep the new
    reference in a registered slot until its retaining store has finished.
    """
    groups = stack_alloc(2 * C_POINTER_SIZE)
    store_ptr(groups, 0, source)
    store_ptr(groups, C_POINTER_SIZE, derived)
    pcc_gc_frame_enter(global_addr("pcc_exc_group_borrowed_map"), groups)
    item = stack_alloc(C_POINTER_SIZE)
    store_ptr(item, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_exc_state_owned_frame_map"), item)
    target = ptr_add(groups, C_POINTER_SIZE)
    rc: int = py_exc_state_ensure_slot(target)
    # A source without a traceback leaves an existing target's traceback
    # alone. Context and cause, in contrast, are always replaced.
    if rc == 0 and py_exc_traceback_len(load_ptr(groups, 0)) != 0:
        store_ptr(item, 0, py_exc_traceback_object(load_ptr(groups, 0)))
        if ptr_is_null(load_ptr(item, 0)) != 0:
            rc = -1
        elif ptr_eq(load_ptr(item, 0), global_load_ptr("py_None")) == 0:
            rc = py_exc_set_traceback(py_exc_state(load_ptr(target, 0)), load_ptr(item, 0))
        py_cleanup_one_root_preserving_exception(item)
    if rc == 0:
        store_ptr(item, 0, py_exc_get_context(load_ptr(groups, 0)))
        value = load_ptr(item, 0)
        if ptr_eq(value, global_load_ptr("py_None")) != 0:
            value = null()
        py_exc_set_context(load_ptr(target, 0), value)
        pcc_gc_store_root(item, null())
        store_ptr(item, 0, py_exc_get_cause(load_ptr(groups, 0)))
        value = load_ptr(item, 0)
        if ptr_eq(value, global_load_ptr("py_None")) != 0:
            value = null()
        # Setting even a missing cause suppresses implicit context.
        py_exc_set_cause(load_ptr(target, 0), value)
        pcc_gc_store_root(item, null())
    else:
        py_runtime_error_if_unset(cstr("exception group"), cstr("cannot copy derived exception state"))
    pcc_gc_frame_leave(item)
    pcc_gc_frame_leave(groups)


@c_abi_export("py_exc_traceback_len")
def py_exc_traceback_len(exc) -> int:
    if ptr_is_null(exc):
        return 0
    exc = py_exc_state(exc)
    if ptr_is_null(exc):
        return 0
    return load_i32(exc, 56)


@c_abi_export("py_dealloc_exc")
def py_dealloc_exc(o) -> None:
    pcc_diagnostics_runtime_log_event_code(6, 7, 12, 0, o)
    # ->exc_class
    cls = pcc_gc_load_ptr(o, ptr_add(o, 16))
    if not ptr_is_null(cls):
        py_decref(cls)
    # ->message
    msg = pcc_gc_load_ptr(o, ptr_add(o, 24))
    if not ptr_is_null(msg):
        py_decref(msg)
    # ->cause
    cause = pcc_gc_load_ptr(o, ptr_add(o, 32))
    if not ptr_is_null(cause):
        py_decref(cause)
    # ->context
    ctx = pcc_gc_load_ptr(o, ptr_add(o, 40))
    if not ptr_is_null(ctx):
        py_decref(ctx)
    # ->dict
    attrs = pcc_gc_load_ptr(o, ptr_add(o, 64))
    if not ptr_is_null(attrs):
        py_decref(attrs)
    # ->members
    members = pcc_gc_load_ptr(o, ptr_add(o, 72))
    if not ptr_is_null(members):
        py_decref(members)
    # ->tb_head
    head = pcc_gc_load_ptr(o, ptr_add(o, 80))
    if not ptr_is_null(head):
        py_decref(head)
    # ->traceback (malloc'd array, free not decref), with the strings of
    # records rebuilt from an assigned traceback
    tb = load_ptr(o, 48)
    if not ptr_is_null(tb):
        index: int = 0
        while index < load_i32(o, 56):
            record = ptr_add(tb, index * 48)
            if (load_i32(record, 28) & 1) != 0:
                free(load_ptr(record, 0))
                free(load_ptr(record, 8))
                if not ptr_is_null(load_ptr(record, 16)):
                    free(load_ptr(record, 16))
            index = index + 1
        free(tb)
    pcc_gc_free_object_memory(o)


# The unicode errors use the owned/traced message slot.
# Record[0] is .args, initially the constructor tuple; [1:6] are independently
# mutable attributes; [6] is the immutable builtin tag. The explicit flag
# distinguishes this record from a legacy message or user-supplied tuple.
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_from_splat = extern("py_tuple_from_splat", (c_ptr,), c_ptr)
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)
py_bytes_from_obj = extern("py_bytes_from_obj", (c_ptr,), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_number_check = extern("py_number_check", (c_ptr,), c_int64)
py_index_ssize = extern("py_index_ssize", (c_ptr,), c_int64)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
define_global_i32("pcc_unicode_borrowed_map", -2)
define_global_i32("pcc_unicode_owned_map", 8)


# Class layout bit after _BASES_OPEN in py_class_create. Only the root
# BaseExceptionGroup carries it. Its subclasses inherit the member layout
# through their MRO, including classes with a second, plain Exception base.
_GROUP_LAYOUT = 8192
_GROUP_MEMBERS = 72
_GROUP_CLASS = 0
_GROUP_ARGS = 1
_GROUP_FIELDS = 2


@c_abi_export("py_exc_mark_group_layout")
def py_exc_mark_group_layout(cls) -> None:
    if ptr_is_null(cls) == 0 and _type_of(cls) == PY_TYPE_CLASS:
        atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _GROUP_LAYOUT, "release")


def _has_group_layout(cls) -> int:
    if ptr_is_null(cls) != 0 or _type_of(cls) != PY_TYPE_CLASS:
        return 0
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if (atomic_load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET, "acquire") & _GROUP_LAYOUT) != 0:
            return 1
        index = index + 1
    return 0


@c_abi_export("py_exc_group_new")
def py_exc_group_new(cls, args, fields):
    """Finish BaseExceptionGroup.__new__ after the Python sequence checks.

    This is the allocation and args initialization of BaseException.__new__.
    Its result is still private. The traced members slot owns one immutable
    snapshot (message, children, display) independently of args and __dict__.
    Class construction rejects a second, incompatible member layout.
    """
    if (_has_group_layout(cls) == 0 or ptr_is_null(args) != 0 or _type_of(args) != PY_TYPE_TUPLE
            or py_tuple_len(args) != 2 or ptr_is_null(fields) != 0 or _type_of(fields) != PY_TYPE_TUPLE
            or py_tuple_len(fields) != 3):
        py_raise_owned(py_exc_new(3, cstr("invalid exception group constructor")))
        return null()
    inputs = stack_alloc(3 * C_POINTER_SIZE)
    store_ptr(inputs, _GROUP_CLASS * C_POINTER_SIZE, cls)
    store_ptr(inputs, _GROUP_ARGS * C_POINTER_SIZE, args)
    store_ptr(inputs, _GROUP_FIELDS * C_POINTER_SIZE, fields)
    pcc_gc_frame_enter(global_addr("pcc_exc_group_inputs_map"), inputs)
    owned = stack_alloc(C_POINTER_SIZE)
    store_ptr(owned, 0, null())
    pcc_gc_frame_enter(global_addr("pcc_exc_state_owned_frame_map"), owned)
    instance = py_instance_new(load_ptr(inputs, _GROUP_CLASS * C_POINTER_SIZE))
    if ptr_is_null(instance) == 0:
        # This consumes the instance even on failure.
        store_ptr(owned, 0, py_exception_new_args(instance, load_ptr(inputs, _GROUP_ARGS * C_POINTER_SIZE)))
    ready: int = 0
    if ptr_is_null(load_ptr(owned, 0)) == 0:
        pcc_py_gc_minor_graph_lock()
        state = py_exc_state(pcc_gc_load_ptr(null(), owned))
        if ptr_is_null(state) == 0 and ptr_is_null(pcc_gc_load_ptr(state, ptr_add(state, _GROUP_MEMBERS))) != 0:
            # A fresh empty slot releases nothing while the graph is locked.
            snapshot = pcc_gc_load_ptr(null(), ptr_add(inputs, _GROUP_FIELDS * C_POINTER_SIZE))
            pcc_gc_store_ptr(state, ptr_add(state, _GROUP_MEMBERS), snapshot)
            ready = 1
        pcc_py_gc_minor_graph_unlock()
    if ready == 0:
        py_runtime_error_if_unset(cstr("exception group"), cstr("cannot initialize group state"))
        py_cleanup_one_root_preserving_exception(owned)
    pcc_gc_frame_leave(owned)
    pcc_gc_frame_leave(inputs)
    return pcc_gc_take_slot(owned)


@c_abi_export("py_exc_group_field")
def py_exc_group_field(group, index: int):
    """Return one owned field. The caller keeps the immutable snapshot alive."""
    state = py_exc_state(group)
    if (ptr_is_null(state) == 0 and index >= 0 and index < 3 and ptr_eq(group, state) == 0
            and _has_group_layout(pcc_gc_load_ptr(group, ptr_add(group, PYINSTANCEOBJECT_CLS_OFFSET))) != 0):
        fields = pcc_gc_load_ptr(state, ptr_add(state, _GROUP_MEMBERS))
        if ptr_is_null(fields) == 0 and _type_of(fields) == PY_TYPE_TUPLE and py_tuple_len(fields) == 3:
            return py_tuple_get(fields, index)
    py_raise_owned(py_exc_new(3, cstr("uninitialized exception group")))
    return null()


@c_abi_export("py_exc_group_classify")
def py_exc_group_classify(items) -> int:
    """Classify the tuple snapshot for BaseExceptionGroup.__new__.

    Return 1 for Exception children only, 0 if a BaseException outside
    Exception occurs, or -(index + 1) for the first non-exception. Use
    the same real class identities as except. A user-provided __class__
    cannot turn an arbitrary value into a group member.
    """
    if ptr_is_null(items) != 0 or _type_of(items) != PY_TYPE_TUPLE:
        return -1
    # Looking up existing classes and walking their MROs never allocates.
    base = py_exc_builtin_class_if_made(0)
    exception = py_exc_builtin_class_if_made(1)
    count: int = py_tuple_len(items)
    index: int = 0
    only_exceptions: int = 1
    while index < count:
        child = pcc_gc_load_ptr(items, ptr_add(items, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE))
        # py_exc_matches accepts classes as well as instances.
        if ptr_is_null(child) != 0 or _type_of(child) == PY_TYPE_CLASS:
            return -1 - index
        if py_exc_matches(child, exception) == 0:
            if py_exc_matches(child, base) == 0:
                return -1 - index
            only_exceptions = 0
        index = index + 1
    return only_exceptions


def _next_exc_family(family: int) -> int:
    if family == 0:
        return 14  # PY_EXC_OSERROR
    if family == 14:
        return 20  # PY_EXC_IMPORTERROR
    if family == 20:
        return 6  # PY_EXC_ATTRIBUTEERROR
    if family == 6:
        return 10  # PY_EXC_NAMEERROR
    if family == 10:
        return 49  # PY_EXC_SYNTAXERROR
    if family == 49:
        return 8  # PY_EXC_STOPITERATION
    if family == 8:
        return 53  # PY_EXC_SYSTEMEXIT
    if family == 53:
        return 58  # PY_EXC_UNICODEDECODEERROR, then the encode and translate errors
    if family == 58 or family == 59:
        return family + 1
    return 0


@c_abi_export("py_exc_member_family")
def py_exc_member_family(exc) -> int:
    """The builtin exception family with members of its own that ``exc`` (an
    exception object, a user exception instance or an exception class)
    belongs to: 14 for OSError and its subclasses, 20 for ImportError
    (ModuleNotFoundError included), 6 for AttributeError, 10 for NameError
    (UnboundLocalError included), 49 for SyntaxError (IndentationError and
    TabError included), 8 for StopIteration, 53 for SystemExit, 58, 59 and 60
    for UnicodeDecodeError, UnicodeEncodeError and UnicodeTranslateError; 0
    for any other. A class that was never made has no instances, so the probe never
    builds one."""
    family: int = _next_exc_family(0)
    while family != 0:
        cls = py_exc_builtin_class_if_made(family)
        if ptr_is_null(cls) == 0 and py_exc_matches(exc, cls) != 0:
            return family
        family = _next_exc_family(family)
    return 0


@c_abi_export("py_exc_layout_count")
def py_exc_layout_count(cls) -> int:
    """How many builtin exception classes with members of their own ``cls``
    derives from. Each lays out its instances differently, so two conflict."""
    count: int = _has_group_layout(cls)
    family: int = _next_exc_family(0)
    while family != 0:
        base = py_exc_builtin_class_if_made(family)
        if ptr_is_null(base) == 0 and py_exc_matches(cls, base) != 0:
            count = count + 1
        family = _next_exc_family(family)
    return count


@c_abi_export("py_unicode_error_member")
def py_unicode_error_member(name) -> int:
    """The field of a unicode error's record with member ``name``, or -1."""
    if strcmp(name, cstr("encoding")) == 0:
        return 1
    if strcmp(name, cstr("object")) == 0:
        return 2
    if strcmp(name, cstr("start")) == 0:
        return 3
    if strcmp(name, cstr("end")) == 0:
        return 4
    if strcmp(name, cstr("reason")) == 0:
        return 5
    return -1


@c_abi_export("py_os_error_member")
def py_os_error_member(name) -> int:
    """The payload field of OSError's member ``name``, or -1."""
    if strcmp(name, cstr("errno")) == 0:
        return 1
    if strcmp(name, cstr("strerror")) == 0:
        return 2
    if strcmp(name, cstr("filename")) == 0:
        return 3
    if strcmp(name, cstr("filename2")) == 0:
        return 4
    if strcmp(name, cstr("characters_written")) == 0:
        return 5
    if strcmp(name, cstr("winerror")) == 0 and load_i8(target_sys_platform(), 0) == 119:
        return 6
    return -1


def _syntax_error_member(name) -> int:
    """Where SyntaxError's member ``name`` comes from: 0 for msg, 1 to 6 for
    the items of the details tuple, 7 for print_file_and_line; -1 when
    SyntaxError has no such member."""
    if strcmp(name, cstr("msg")) == 0:
        return 0
    if strcmp(name, cstr("filename")) == 0:
        return 1
    if strcmp(name, cstr("lineno")) == 0:
        return 2
    if strcmp(name, cstr("offset")) == 0:
        return 3
    if strcmp(name, cstr("text")) == 0:
        return 4
    if strcmp(name, cstr("end_lineno")) == 0:
        return 5
    if strcmp(name, cstr("end_offset")) == 0:
        return 6
    if strcmp(name, cstr("print_file_and_line")) == 0:
        return 7
    return -1


@c_abi_export("py_syntax_error_argument")
def py_syntax_error_argument(state, name):
    """Member ``name`` of a SyntaxError as its arguments give it, a NEW
    reference: msg is the first one, and the second of exactly two, a tuple
    or list, holds filename, lineno, offset, text, end_lineno and end_offset.
    None for what they do not give. ``state`` is the native exception object
    (py_exc_state)."""
    member: int = _syntax_error_member(name)
    result = null()
    args = py_exc_get_args(state)
    if ptr_is_null(args) != 0:
        return null()
    count: int = py_tuple_len(args)
    if member == 0 and count > 0:
        result = py_tuple_get(args, 0)
    elif member > 0 and member < 7 and count == 2:
        details = py_tuple_get(args, 1)
        tag: int = _type_of(details)
        if tag == PY_TYPE_TUPLE and member <= py_tuple_len(details):
            result = py_tuple_get(details, member - 1)
        elif tag == PY_TYPE_LIST and member <= py_list_len(details):
            result = py_list_get(details, member - 1)
        py_decref(details)
    py_decref(args)
    if ptr_is_null(result) != 0:
        result = global_load_ptr("py_None")
        py_incref(result)
    return result


@c_abi_export("py_exc_has_member")
def py_exc_has_member(exc, name) -> int:
    """1 when ``name`` (a C string) is a member of the builtin exception
    family of ``exc`` (as py_exc_member_family takes it): ImportError's
    name, path, name_from and msg, AttributeError's name and obj,
    NameError's name, StopIteration's value, SystemExit's code, OSError's
    errno, strerror, filename, filename2 and characters_written (and winerror
    on Windows), SyntaxError's msg, filename, lineno, offset, text, end_lineno,
    end_offset and print_file_and_line, the unicode errors' encoding, object,
    start, end and reason. CPython keeps them outside the instance dict."""
    first: int = load_i8(name, 0)
    # n(ame, name_from), p(ath, print_file_and_line), o(bj, offset), m(sg),
    # e(rrno, end, end_lineno, end_offset, encoding), f(ilename, filename2),
    # l(ineno), t(ext), c(ode, characters_written), s(trerror, start),
    # v(alue), w(inerror), r(eason)
    if (first != 110 and first != 112 and first != 111 and first != 109
            and first != 101 and first != 102 and first != 108 and first != 116
            and first != 99 and first != 115 and first != 118 and first != 119
            and first != 114):
        return 0
    family: int = py_exc_member_family(exc)
    if family == 0:
        return 0
    if family == 49:
        return 1 if _syntax_error_member(name) >= 0 else 0
    if family == 14:
        return 1 if py_os_error_member(name) >= 0 else 0
    if family >= 58:
        return 1 if py_unicode_error_member(name) >= 0 else 0
    if family == 8:
        return 1 if strcmp(name, cstr("value")) == 0 else 0
    if family == 53:
        return 1 if strcmp(name, cstr("code")) == 0 else 0
    if strcmp(name, cstr("name")) == 0:
        return 1
    if family == 20:
        if strcmp(name, cstr("path")) == 0 or strcmp(name, cstr("name_from")) == 0:
            return 1
        return 1 if strcmp(name, cstr("msg")) == 0 else 0
    if family == 6:
        return 1 if strcmp(name, cstr("obj")) == 0 else 0
    return 0


@c_abi_export("py_exc_member_value")
def py_exc_member_value(exc, name, family: int):
    """Member ``name`` (a C string) of exception ``exc`` (a builtin exception
    object, or a user exception instance, whose state object holds it) when
    it is set and ``exc`` is of builtin exception family ``family``
    (py_exc_member_family), a NEW reference; else NULL without an
    exception."""
    state = py_exc_state(exc)
    if ptr_is_null(state) != 0:
        return null()
    members = pcc_gc_load_ptr(state, ptr_add(state, 72))
    if ptr_is_null(members) != 0 or py_exc_member_family(exc) != family:
        return null()
    key = py_str_new(name, strlen(name))
    if ptr_is_null(key) != 0:
        return null()
    members = py_exc_members(py_exc_state(exc), 0)
    result = null()
    if ptr_is_null(members) == 0:
        result = py_dict_get(members, key)
        py_decref(members)
    py_decref(key)
    return result


def _unicode_tuple_put(slots, tuple_offset: int, index: int, value_offset: int) -> None:
    # Setters may park. These are NEW tuple slots, rooted in ``slots``.
    target_slot = ptr_add(slots, tuple_offset)
    value_slot = ptr_add(slots, value_offset)
    py_tuple_set_item(load_ptr(target_slot, 0), index, load_ptr(value_slot, 0))


def _unicode_finish(borrowed, owned, success: int):
    i: int = 1
    while i < 8:
        pcc_gc_store_root(ptr_add(owned, i * 8), null())
        i = i + 1
    if success == 0:
        pcc_gc_store_root(owned, null())
    pcc_gc_frame_leave(owned)
    pcc_gc_frame_leave(borrowed)
    if success == 0:
        return null()
    return pcc_gc_take_slot(owned)


def _unicode_copy_cstr(out, offset: int, text) -> int:
    i: int = 0
    while load_i8(text, i) != 0:
        store_i8(out, offset, load_i8(text, i))
        offset = offset + 1
        i = i + 1
    return offset


def _unicode_arity_error(wanted: int, count: int) -> None:
    out = stack_alloc(96)
    offset: int = _unicode_copy_cstr(
        out, 0, cstr("function takes exactly 4 arguments (") if wanted == 4 else cstr("function takes exactly 5 arguments ("))
    digits = stack_alloc(24)
    size: int = 0
    while count > 9:
        store_i8(digits, size, 48 + count % 10)
        size = size + 1
        count = count // 10
    store_i8(digits, size, 48 + count)
    size = size + 1
    while size > 0:
        size = size - 1
        store_i8(out, offset, load_i8(digits, size))
        offset = offset + 1
    offset = _unicode_copy_cstr(out, offset, cstr(" given)"))
    store_i8(out, offset, 0)
    py_raise_owned(py_exc_new(3, out))


def _unicode_type_error(slots, offset: int, argument: int) -> None:
    slot = ptr_add(slots, offset)
    name_slot = ptr_add(slots, 16)
    # py_obj_type_name returns a NEW managed str, not a borrowed char pointer.
    store_ptr(name_slot, 0, py_obj_type_name(load_ptr(slot, 0)))
    if ptr_is_null(load_ptr(name_slot, 0)):
        return
    name = py_str_utf8(load_ptr(name_slot, 0))
    message = malloc(py_str_byte_len(load_ptr(name_slot, 0)) + 48)
    if ptr_is_null(message) == 0:
        end: int = 0
        if argument == 0:
            end = _unicode_copy_cstr(message, 0, cstr("a bytes-like object is required, not '"))
        else:
            end = _unicode_copy_cstr(message, 0, cstr("argument "))
            store_i8(message, end, 48 + argument)
            end = _unicode_copy_cstr(message, end + 1, cstr(" must be str, not "))
        end = _unicode_copy_cstr(message, end, name)
        if argument == 0:
            store_i8(message, end, 39)
            end = end + 1
        store_i8(message, end, 0)
    pcc_gc_store_root(name_slot, null())
    if ptr_is_null(message) == 0:
        py_raise_owned(py_exc_new(3, message))
        free(message)


def _unicode_constructor_index(owned, offset: int) -> int:
    source_slot = ptr_add(owned, offset)
    result_slot = ptr_add(owned, 16)
    # Invoke __index__ exactly once, retaining the full arbitrary-precision
    # result until the platform-sized conversion has been checked.
    store_ptr(result_slot, 0, py_obj_index(load_ptr(source_slot, 0)))
    if ptr_is_null(load_ptr(result_slot, 0)):
        return 0
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    number: int = py_int_to_i64(load_ptr(result_slot, 0), overflow)
    if load_i32(overflow, 0) == 0:
        pcc_gc_store_root(source_slot, load_ptr(result_slot, 0))
    pcc_gc_store_root(result_slot, null())
    if load_i32(overflow, 0) != 0:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C ssize_t")))
        return 0
    return 1


def _unicode_record(borrowed, owned, type_tag: int) -> int:
    """Make the record of the unicode error with tag ``type_tag`` from the
    argument tuple in ``borrowed``, in the second slot of ``owned``. 0 with
    the exception. The arguments of a translate error have no encoding."""
    first: int = 1 if type_tag == 60 else 0
    args = pcc_gc_load_ptr(null(), borrowed)
    count: int = py_tuple_len(args)
    if count != 5 - first:
        _unicode_arity_error(5 - first, count)
        return 0
    # Snapshot constructor arguments before invoking any __index__ method.
    i: int = first
    while i < 5:
        store_ptr(owned, 24 + i * 8, py_tuple_get(load_ptr(borrowed, 0), i - first))
        i = i + 1
    if first == 0 and _type_of(pcc_gc_load_ptr(null(), ptr_add(owned, 24))) != PY_TYPE_STR:
        _unicode_type_error(owned, 24, 1)
        return 0
    source_tag: int = _type_of(pcc_gc_load_ptr(null(), ptr_add(owned, 32)))
    if type_tag != 58 and source_tag != PY_TYPE_STR:
        _unicode_type_error(owned, 32, 2 - first)
        return 0
    if _unicode_constructor_index(owned, 40) == 0:
        return 0
    if _unicode_constructor_index(owned, 48) == 0:
        return 0
    if _type_of(pcc_gc_load_ptr(null(), ptr_add(owned, 56))) != PY_TYPE_STR:
        _unicode_type_error(owned, 56, 5 - first)
        return 0
    if type_tag == 58 and source_tag != PY_TYPE_BYTES:
        # The other arguments are checked before this one is converted.
        if source_tag != PY_TYPE_BYTEARRAY and source_tag != PY_TYPE_MEMORYVIEW:
            _unicode_type_error(owned, 32, 0)
            return 0
        # Buffer conversion owns and leases the actual payload leaf, so
        # a memoryview's base may move independently of the outer view.
        source_slot = ptr_add(owned, 32)
        store_ptr(owned, 16, py_bytes_from_obj(load_ptr(source_slot, 0)))
        if ptr_is_null(load_ptr(owned, 16)):
            return 0
        pcc_gc_store_root(source_slot, load_ptr(owned, 16))
        pcc_gc_store_root(ptr_add(owned, 16), null())
    store_ptr(owned, 8, py_tuple_new(7))
    if ptr_is_null(load_ptr(owned, 8)):
        return 0
    args = pcc_gc_load_ptr(null(), borrowed)
    py_incref(args)
    store_ptr(owned, 16, args)
    _unicode_tuple_put(owned, 8, 0, 16)
    i = first
    while i < 5:
        _unicode_tuple_put(owned, 8, i + 1, 24 + i * 8)
        i = i + 1
    pcc_gc_store_root(ptr_add(owned, 16), null())
    store_ptr(owned, 16, py_int_from_i64(type_tag))
    _unicode_tuple_put(owned, 8, 6, 16)
    return 1


def _unicode_constructor_body(borrowed, owned, type_tag: int) -> int:
    if _unicode_record(borrowed, owned, type_tag) == 0:
        return 0
    store_ptr(owned, 0, py_exc_new(type_tag, null()))
    if ptr_is_null(load_ptr(owned, 0)):
        return 0
    _exc_store_constructed_slot(owned, owned, 8, 24)
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), owned)
    atomic_rmw_i32("or", error, 12, PY_FLAG_EXC_UNICODE_PAYLOAD, "relaxed")
    pcc_py_gc_minor_graph_unlock()
    return 1


def _unicode_error_new(args, type_tag: int):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, args)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    success: int = _unicode_constructor_body(borrowed, owned, type_tag)
    return _unicode_finish(borrowed, owned, success)


@c_abi_export("py_unicode_encode_error_new")
def py_unicode_encode_error_new(args):
    return _unicode_error_new(args, 59)


@c_abi_export("py_unicode_decode_error_new")
def py_unicode_decode_error_new(args):
    return _unicode_error_new(args, 58)


@c_abi_export("py_unicode_translate_error_new")
def py_unicode_translate_error_new(args):
    return _unicode_error_new(args, 60)


def _unicode_error_normalize(value, type_tag: int):
    """Normalize a PyErr value: existing instance, argument tuple, or one arg."""
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, value)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    current = pcc_gc_load_ptr(null(), borrowed)
    tag: int = -1
    if ptr_is_null(current) == 0:
        tag = _type_of(current)
    matched: int = 0
    if tag == PY_TYPE_EXC:
        class_slot = ptr_add(borrowed, 8)
        store_ptr(class_slot, 0, py_exc_builtin_class(type_tag))
        matched = py_exc_matches(load_ptr(borrowed, 0), load_ptr(class_slot, 0))
    if matched != 0:
        pcc_py_gc_minor_graph_lock()
        pcc_gc_store_root(owned, pcc_gc_load_ptr(null(), borrowed))
        pcc_py_gc_minor_graph_unlock()
        return _unicode_finish(borrowed, owned, 1)
    if tag == PY_TYPE_TUPLE:
        pcc_py_gc_minor_graph_lock()
        pcc_gc_store_root(ptr_add(owned, 8), pcc_gc_load_ptr(null(), borrowed))
        pcc_py_gc_minor_graph_unlock()
    else:
        count: int = 0 if tag < PY_TYPE_NONE else 1
        store_ptr(owned, 8, py_tuple_new(count))
        if count != 0 and ptr_is_null(load_ptr(owned, 8)) == 0:
            pcc_py_gc_minor_graph_lock()
            pcc_gc_store_root(ptr_add(owned, 16), pcc_gc_load_ptr(null(), borrowed))
            pcc_py_gc_minor_graph_unlock()
            _unicode_tuple_put(owned, 8, 0, 16)
    if ptr_is_null(load_ptr(owned, 8)) == 0:
        store_ptr(owned, 0, _unicode_error_new(pcc_gc_load_ptr(null(), ptr_add(owned, 8)), type_tag))
    return _unicode_finish(borrowed, owned, 0 if ptr_is_null(load_ptr(owned, 0)) else 1)


@c_abi_export("py_unicode_encode_error_normalize")
def py_unicode_encode_error_normalize(value):
    return _unicode_error_normalize(value, 59)


@c_abi_export("py_unicode_decode_error_normalize")
def py_unicode_decode_error_normalize(value):
    return _unicode_error_normalize(value, 58)


@c_abi_export("py_unicode_decode_error_of_buffer")
def py_unicode_decode_error_of_buffer(data, count: int, encoding, start: int, end: int, reason):
    """The UnicodeDecodeError of a buffer that would not decode, NEW."""
    # data/encoding/reason are caller-stable native buffers, never borrowed
    # interiors of movable Python objects. py_bytes_new copies all count bytes,
    # including embedded NULs, before the caller may release its buffer.
    borrowed = stack_alloc(16)
    memset(borrowed, 0, 16)
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    store_ptr(owned, 24, py_bytes_new(data, count))
    if ptr_is_null(load_ptr(owned, 24)) == 0:
        store_ptr(owned, 8, py_tuple_new(5))
        store_ptr(owned, 16, py_str_new(encoding, strlen(encoding)))
        store_ptr(owned, 32, py_int_from_i64(start))
        store_ptr(owned, 40, py_int_from_i64(end))
        store_ptr(owned, 48, py_str_new(reason, strlen(reason)))
        complete: int = 1
        i: int = 1
        while i < 7:
            if ptr_is_null(pcc_gc_load_ptr(null(), ptr_add(owned, i * 8))):
                complete = 0
            i = i + 1
        if complete != 0:
            i = 0
            while i < 5:
                _unicode_tuple_put(owned, 8, i, 16 + i * 8)
                i = i + 1
            store_ptr(owned, 0, py_unicode_decode_error_new(pcc_gc_load_ptr(null(), ptr_add(owned, 8))))
    return _unicode_finish(borrowed, owned, 0 if ptr_is_null(load_ptr(owned, 0)) else 1)


@c_abi_export("py_unicode_decode_error_from_buffer")
def py_unicode_decode_error_from_buffer(data, count: int, encoding, start: int, end: int, reason) -> None:
    result = py_unicode_decode_error_of_buffer(data, count, encoding, start, end, reason)
    if ptr_is_null(result) == 0:
        py_raise_owned(result)


@c_abi_export("py_unicode_encode_error")
def py_unicode_encode_error(obj, encoding, start: int, end: int, reason) -> None:
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, obj)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    store_ptr(owned, 8, py_tuple_new(5))
    store_ptr(owned, 16, py_str_new(encoding, strlen(encoding)))
    source = pcc_gc_load_ptr(null(), borrowed)
    py_incref(source)
    store_ptr(owned, 24, source)
    store_ptr(owned, 32, py_int_from_i64(start))
    store_ptr(owned, 40, py_int_from_i64(end))
    store_ptr(owned, 48, py_str_new(reason, strlen(reason)))
    complete: int = 1
    i: int = 1
    while i < 7:
        if ptr_is_null(pcc_gc_load_ptr(null(), ptr_add(owned, i * 8))):
            complete = 0
        i = i + 1
    if complete != 0:
        i = 0
        while i < 5:
            _unicode_tuple_put(owned, 8, i, 16 + i * 8)
            i = i + 1
        store_ptr(owned, 0, py_unicode_encode_error_new(pcc_gc_load_ptr(null(), ptr_add(owned, 8))))
        complete = 0 if ptr_is_null(load_ptr(owned, 0)) else 1
    result = _unicode_finish(borrowed, owned, complete)
    if ptr_is_null(result) == 0:
        py_raise_owned(result)


def _exc_primary_argument(error):
    # Keep the legacy BORROWED args[0] contract without leaking the private
    # record; the raw handoff goes through the frame's second slot.
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), borrowed)
    flags: int = load_i32(error, 12)
    value = pcc_gc_load_ptr(error, ptr_add(error, 24))
    if (flags & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)) != 0:
        args = pcc_gc_load_ptr(value, ptr_add(value, PYTUPLEOBJECT_ITEMS_OFFSET))
        value = null()
        if py_tuple_len(args) > 0:
            value = pcc_gc_load_ptr(args, ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET))
    elif (flags & PY_FLAG_EXC_ARGS_TUPLE) != 0:
        # The slot owns args itself, which then has at least two items.
        value = pcc_gc_load_ptr(value, ptr_add(value, PYTUPLEOBJECT_ITEMS_OFFSET))
    store_ptr(borrowed, 8, value)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(ptr_add(borrowed, 8))


@c_abi_export("py_unicode_error_get_field")
def py_unicode_error_get_field(error, index: int):
    """Field ``index`` of ``error``'s record, NEW: None for one not set. An
    error without a record, which __init__ makes, has 0 for the numbers."""
    if (load_i32(error, 12) & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)) == 0:
        if index == 3 or index == 4:
            return py_int_from_i64(0)
        value = global_load_ptr("py_None")
        py_incref(value)
        return value
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), borrowed)
    payload = pcc_gc_load_ptr(error, ptr_add(error, 24))
    value = pcc_gc_load_ptr(payload, ptr_add(payload, PYTUPLEOBJECT_ITEMS_OFFSET + index * 8))
    if ptr_is_null(value):
        value = global_load_ptr("py_None")
    py_incref(value)
    store_ptr(borrowed, 8, value)
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave(borrowed)
    return pcc_gc_take_slot(ptr_add(borrowed, 8))


@c_abi_export("py_unicode_error_set_field")
def py_unicode_error_set_field(error, index: int, value) -> int:
    """Set field ``index`` of ``error``'s record; NULL ``value`` unsets it."""
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, value)
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    ok: int = 1
    if index == 0:
        # CPython changes args independently of the five private fields and
        # consumes an iterable. Preserve exact tuple identity when supplied.
        source_slot = ptr_add(borrowed, 8)
        if _type_of(pcc_gc_load_ptr(null(), source_slot)) == PY_TYPE_TUPLE:
            pcc_py_gc_minor_graph_lock()
            pcc_gc_store_root(ptr_add(owned, 8), pcc_gc_load_ptr(null(), source_slot))
            pcc_py_gc_minor_graph_unlock()
        else:
            store_ptr(owned, 8, py_tuple_from_splat(load_ptr(source_slot, 0)))
            if ptr_is_null(load_ptr(owned, 8)):
                ok = 0
    elif (index == 3 or index == 4) and ptr_is_null(value) != 0:
        py_raise_owned(py_exc_new(3, cstr("can't delete numeric/char attribute")))
        ok = 0
    elif index == 3 or index == 4:
        tag: int = _type_of(pcc_gc_load_ptr(null(), ptr_add(borrowed, 8)))
        if tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
            py_raise_owned(py_exc_new(3, cstr("an integer is required")))
            ok = 0
        else:
            overflow = stack_alloc(8)
            store_i32(overflow, 0, 0)
            number: int = py_int_to_i64(pcc_gc_load_ptr(null(), ptr_add(borrowed, 8)), overflow)
            if load_i32(overflow, 0) != 0:
                py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C ssize_t")))
                ok = 0
            else:
                store_ptr(owned, 8, py_int_from_i64(number))
    if ok != 0:
        plan = stack_alloc(128)
        pcc_gc_store_ptr_plan_init(plan, null(), pcc_gc_backend())
        # Payload tuples are internal mutable records. Track unconditionally
        # before publishing a new edge (including a possible cycle).
        error = pcc_gc_load_ptr(null(), borrowed)
        py_gc_track(pcc_gc_load_ptr(error, ptr_add(error, 24)))
        pcc_py_gc_minor_graph_lock()
        error = pcc_gc_load_ptr(null(), borrowed)
        payload = pcc_gc_load_ptr(error, ptr_add(error, 24))
        replacement = pcc_gc_load_ptr(null(), ptr_add(borrowed, 8))
        if index == 0 or index == 3 or index == 4:
            replacement = pcc_gc_load_ptr(null(), ptr_add(owned, 8))
        pcc_gc_store_ptr_plan_commit_locked(plan, payload, ptr_add(payload, PYTUPLEOBJECT_ITEMS_OFFSET + index * 8), replacement)
        pcc_py_gc_minor_graph_unlock()
        # Release the displaced object outside the graph lease. It may run
        # arbitrary finalizers, reenter this setter, or resurrect itself.
        pcc_gc_store_ptr_plan_finish(plan)
    _unicode_finish(borrowed, owned, 0)
    return 0 if ok != 0 else -1


@c_abi_export("py_unicode_error_ensure_record")
def py_unicode_error_ensure_record(error, family: int) -> int:
    """Give ``error``, the native object of an exception of the unicode error
    ``family``, a record with no field set when it has none. 0, or -1 with
    the exception."""
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    ok: int = _exc_ensure_record(borrowed, owned, family)
    _unicode_finish(borrowed, owned, 0)
    return 0 if ok != 0 else -1


@c_abi_export("py_unicode_error_init")
def py_unicode_error_init(error, family: int, args) -> int:
    """The __init__ of the unicode error ``family`` on ``error``, a native
    exception object: it keeps the tuple ``args``, and then sets the fields.
    0, or -1 with the exception and the earlier fields."""
    if py_exc_set_args(error, args) != 0:
        return -1
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, args)
    store_ptr(borrowed, 8, error)
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    ok: int = _unicode_record(borrowed, owned, family)
    if ok != 0:
        _exc_publish_record(ptr_add(borrowed, 8), owned, PY_FLAG_EXC_UNICODE_PAYLOAD, 1)
    _unicode_finish(borrowed, owned, 0)
    return 0 if ok != 0 else -1


# OSError fields are independent of .args, exactly as in the Unicode record.
# Legacy message-only runtime helpers still convert lazily in the setter. The
# positional constructor below builds the same record in the already traced
# message slot; no exception-layout or collector-specific extension is needed.
pcc_errno_exception_kind = extern("pcc_errno_exception_kind", (c_int32,), c_int64)
pcc_errno_from_windows = extern("pcc_errno_from_windows", (c_int64,), c_int64)

# Reuse the existing two-borrowed/eight-owned construction frame. These are
# byte offsets, matching _unicode_tuple_put and _unicode_finish.
_OS_NEW_ERROR = 0
_OS_NEW_PAYLOAD = 8
_OS_NEW_ARGS = 16
_OS_NEW_ERRNO = 24
_OS_NEW_STRERROR = 32
_OS_NEW_FILENAME = 40
_OS_NEW_FILENAME2 = 48
_OS_NEW_TEMP = 56


# The payload tuple: args, errno, strerror, filename, filename2,
# characters_written and winerror, which only Windows sets. NULL is an unset
# field.
_OS_PAYLOAD_FIELDS = 7
_OS_FIELD_WRITTEN = 5
_OS_FIELD_WINERROR = 6


def _os_error_written_object(source, destination) -> int:
    """Store the int characters_written keeps for the object in slot
    ``source`` into the empty slot ``destination``; 0 with an exception.
    -1 stands for "not set", as in CPython."""
    written: int = py_index_ssize(load_ptr(source, 0))
    if py_err_occurred():
        return 0
    if written == -1:
        return 1
    store_ptr(destination, 0, py_int_from_i64(written))
    return 0 if ptr_is_null(load_ptr(destination, 0)) else 1


def _os_error_argument(borrowed, owned, index: int, destination: int) -> int:
    store_ptr(owned, destination, py_tuple_get(load_ptr(borrowed, 0), index))
    return 0 if ptr_is_null(load_ptr(owned, destination)) else 1


def _os_error_adopt_args(owned) -> None:
    """Move the tuple in the temporary slot to the slot of the arguments."""
    pcc_py_gc_minor_graph_lock()
    pcc_gc_store_root(ptr_add(owned, _OS_NEW_ARGS),
        pcc_gc_load_ptr(null(), ptr_add(owned, _OS_NEW_TEMP)))
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_root(ptr_add(owned, _OS_NEW_TEMP), null())


def _os_error_windows_errno(borrowed, owned, count: int) -> int:
    """An int winerror gives the error its errno, in the arguments as well."""
    if _os_error_argument(borrowed, owned, 3, _OS_NEW_TEMP) == 0:
        return 0
    slot = ptr_add(owned, _OS_NEW_TEMP)
    tag: int = _type_of(pcc_gc_load_ptr(null(), slot))
    if tag != PY_TYPE_INT and tag != PY_TYPE_BOOL:
        pcc_gc_store_root(slot, null())
        return 1
    overflow = stack_alloc(4)
    store_i32(overflow, 0, 0)
    code: int = py_int_to_i64(load_ptr(slot, 0), overflow)
    pcc_gc_store_root(slot, null())
    if py_err_occurred():
        return 0
    if load_i32(overflow, 0) != 0 or code < -2147483648 or code > 2147483647:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C long")))
        return 0
    errno_slot = ptr_add(owned, _OS_NEW_ERRNO)
    pcc_gc_store_root(errno_slot, null())
    store_ptr(errno_slot, 0, py_int_from_i64(pcc_errno_from_windows(code)))
    store_ptr(slot, 0, py_tuple_new(count))
    if ptr_is_null(load_ptr(errno_slot, 0)) or ptr_is_null(load_ptr(slot, 0)):
        return 0
    _unicode_tuple_put(owned, _OS_NEW_TEMP, 0, _OS_NEW_ERRNO)
    index: int = 1
    while index < count:
        if _os_error_argument(borrowed, owned, index, _OS_NEW_FILENAME) == 0:
            return 0
        _unicode_tuple_put(owned, _OS_NEW_TEMP, index, _OS_NEW_FILENAME)
        pcc_gc_store_root(ptr_add(owned, _OS_NEW_FILENAME), null())
        index = index + 1
    _os_error_adopt_args(owned)
    return 1


def _os_error_constructor_body(borrowed, owned, exception_tag: int) -> int:
    count: int = 0
    if ptr_is_null(pcc_gc_load_ptr(null(), borrowed)):
        store_ptr(owned, _OS_NEW_ARGS, py_tuple_new(0))
        if ptr_is_null(load_ptr(owned, _OS_NEW_ARGS)):
            return 0
    else:
        count = py_tuple_len(load_ptr(borrowed, 0))
        pcc_py_gc_minor_graph_lock()
        args = pcc_gc_load_ptr(null(), borrowed)
        py_incref(args)
        store_ptr(owned, _OS_NEW_ARGS, args)
        pcc_py_gc_minor_graph_unlock()
    kind: int = exception_tag
    windows: int = 1 if load_i8(target_sys_platform(), 0) == 119 else 0
    if count >= 2 and count <= 5:
        if _os_error_argument(borrowed, owned, 0, _OS_NEW_ERRNO) == 0:
            return 0
        if _os_error_argument(borrowed, owned, 1, _OS_NEW_STRERROR) == 0:
            return 0
        if count >= 4 and windows != 0 and _os_error_windows_errno(borrowed, owned, count) == 0:
            return 0
        number_slot = ptr_add(owned, _OS_NEW_ERRNO)
        number_tag: int = _type_of(pcc_gc_load_ptr(null(), number_slot))
        if exception_tag == 14 and (number_tag == PY_TYPE_INT or number_tag == PY_TYPE_BOOL):
            # OSError accepts arbitrary objects, including arbitrary-precision
            # ints. Mapping must neither coerce user objects nor truncate ints.
            overflow = stack_alloc(4)
            store_i32(overflow, 0, 0)
            number: int = py_int_to_i64(load_ptr(number_slot, 0), overflow)
            if py_err_occurred():
                return 0
            if load_i32(overflow, 0) == 0 and number >= -2147483648 and number <= 2147483647:
                kind = pcc_errno_exception_kind(number)
        if count >= 3:
            if _os_error_argument(borrowed, owned, 2, _OS_NEW_FILENAME) == 0:
                return 0
            filename_slot = ptr_add(owned, _OS_NEW_FILENAME)
            if ptr_eq(pcc_gc_load_ptr(null(), filename_slot), global_load_ptr("py_None")):
                pcc_gc_store_root(filename_slot, null())
            elif kind == 43 and py_number_check(load_ptr(filename_slot, 0)) != 0:
                # A BlockingIOError's numeric third argument is the number of
                # characters written, not a filename; args keep every value.
                if _os_error_written_object(filename_slot, ptr_add(owned, _OS_NEW_TEMP)) == 0:
                    return 0
                pcc_gc_store_root(filename_slot, null())
            else:
                if count == 5:
                    if _os_error_argument(borrowed, owned, 4, _OS_NEW_FILENAME2) == 0:
                        return 0
                    second_slot = ptr_add(owned, _OS_NEW_FILENAME2)
                    if ptr_eq(pcc_gc_load_ptr(null(), second_slot), global_load_ptr("py_None")):
                        pcc_gc_store_root(second_slot, null())
                store_ptr(owned, _OS_NEW_TEMP, py_tuple_new(2))
                if ptr_is_null(load_ptr(owned, _OS_NEW_TEMP)):
                    return 0
                _unicode_tuple_put(owned, _OS_NEW_TEMP, 0, _OS_NEW_ERRNO)
                _unicode_tuple_put(owned, _OS_NEW_TEMP, 1, _OS_NEW_STRERROR)
                _os_error_adopt_args(owned)
    store_ptr(owned, _OS_NEW_PAYLOAD, py_tuple_new(_OS_PAYLOAD_FIELDS))
    if ptr_is_null(load_ptr(owned, _OS_NEW_PAYLOAD)):
        return 0
    _unicode_tuple_put(owned, _OS_NEW_PAYLOAD, 0, _OS_NEW_ARGS)
    if not ptr_is_null(pcc_gc_load_ptr(null(), ptr_add(owned, _OS_NEW_TEMP))):
        _unicode_tuple_put(owned, _OS_NEW_PAYLOAD, _OS_FIELD_WRITTEN, _OS_NEW_TEMP)
        pcc_gc_store_root(ptr_add(owned, _OS_NEW_TEMP), null())
    if windows != 0 and (count == 4 or count == 5):
        if _os_error_argument(borrowed, owned, 3, _OS_NEW_TEMP) == 0:
            return 0
        _unicode_tuple_put(owned, _OS_NEW_PAYLOAD, _OS_FIELD_WINERROR, _OS_NEW_TEMP)
    index: int = 1
    while index < 5:
        field: int = _OS_NEW_ERRNO + (index - 1) * 8
        if not ptr_is_null(pcc_gc_load_ptr(null(), ptr_add(owned, field))):
            _unicode_tuple_put(owned, _OS_NEW_PAYLOAD, index, field)
        index = index + 1
    pcc_gc_publish_initialized(pcc_gc_load_ptr(null(), ptr_add(owned, _OS_NEW_PAYLOAD)))
    store_ptr(owned, _OS_NEW_ERROR, py_exc_new(kind, null()))
    if ptr_is_null(load_ptr(owned, _OS_NEW_ERROR)):
        return 0
    _exc_store_constructed_slot(owned, owned, _OS_NEW_PAYLOAD, 24)
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), owned)
    atomic_rmw_i32("or", error, 12, PY_FLAG_EXC_OS_PAYLOAD, "relaxed")
    pcc_py_gc_minor_graph_unlock()
    return 1


@c_abi_export("py_os_error_new")
def py_os_error_new(exception_tag: int, args):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, args)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    success: int = _os_error_constructor_body(borrowed, owned, exception_tag)
    return _unicode_finish(borrowed, owned, success)


def _exc_publish_record(error_slot, owned, flag: int, replace: int) -> None:
    """Let the exception in ``error_slot`` keep the record in the second slot
    of ``owned``, instead of its arguments or an earlier record; without
    ``replace`` one that has a record already keeps that."""
    # Allocating it let other threads run; one may have made a record.
    pcc_gc_publish_initialized(pcc_gc_load_ptr(null(), ptr_add(owned, 8)))
    plan = stack_alloc(128)
    pcc_gc_store_ptr_plan_init(plan, null(), pcc_gc_backend())
    py_gc_track(pcc_gc_load_ptr(null(), ptr_add(owned, 8)))
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), error_slot)
    if replace != 0 or (load_i32(error, 12) & flag) == 0:
        payload = pcc_gc_load_ptr(null(), ptr_add(owned, 8))
        pcc_gc_store_ptr_plan_commit_locked(plan, error, ptr_add(error, 24), payload)
        atomic_rmw_i32("and", error, 12, ~PY_FLAG_EXC_ARGS_TUPLE, "relaxed")
        atomic_rmw_i32("or", error, 12, flag, "relaxed")
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_store_ptr_plan_finish(plan)


def _exc_ensure_record(borrowed, owned, family: int) -> int:
    """Give the exception in ``borrowed`` a record when it has none: OSError's
    for ``family`` 14, else that of the unicode error. 0 with the exception."""
    flag: int = PY_FLAG_EXC_OS_PAYLOAD if family == 14 else PY_FLAG_EXC_UNICODE_PAYLOAD
    error = pcc_gc_load_ptr(null(), borrowed)
    if (load_i32(error, 12) & flag) != 0:
        return 1
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), borrowed)
    # Two or more arguments are in the slot as their tuple; fewer become one.
    args_tuple: int = load_i32(error, 12) & PY_FLAG_EXC_ARGS_TUPLE
    destination: int = 16 if args_tuple != 0 else 24
    pcc_gc_store_root(ptr_add(owned, destination), pcc_gc_load_ptr(error, ptr_add(error, 24)))
    pcc_py_gc_minor_graph_unlock()
    if args_tuple == 0:
        count: int = 0 if ptr_is_null(pcc_gc_load_ptr(null(), ptr_add(owned, 24))) else 1
        store_ptr(owned, 16, py_tuple_new(count))
        if ptr_is_null(load_ptr(owned, 16)):
            return 0
        if count != 0:
            _unicode_tuple_put(owned, 16, 0, 24)
    store_ptr(owned, 8, py_tuple_new(_OS_PAYLOAD_FIELDS))
    if ptr_is_null(load_ptr(owned, 8)):
        return 0
    _unicode_tuple_put(owned, 8, 0, 16)
    # NULL optional fields are initialized absence, distinct from assigning
    # the Python None singleton (which __str__ must render).
    if family != 14:
        pcc_gc_store_root(ptr_add(owned, 24), null())
        store_ptr(owned, 24, py_int_from_i64(0))
        _unicode_tuple_put(owned, 8, 3, 24)
        _unicode_tuple_put(owned, 8, 4, 24)
        pcc_gc_store_root(ptr_add(owned, 24), null())
        store_ptr(owned, 24, py_int_from_i64(family))
        _unicode_tuple_put(owned, 8, 6, 24)
    _exc_publish_record(borrowed, owned, flag, 0)
    pcc_gc_store_root(ptr_add(owned, 8), null())
    pcc_gc_store_root(ptr_add(owned, 16), null())
    pcc_gc_store_root(ptr_add(owned, 24), null())
    return 1


def _os_error_written_is_set(error) -> int:
    if (load_i32(error, 12) & PY_FLAG_EXC_OS_PAYLOAD) == 0:
        return 0
    return (py_os_error_fields_present(error) >> _OS_FIELD_WRITTEN) & 1


@c_abi_export("py_os_error_get_field")
def py_os_error_get_field(error, index: int):
    # Caller dispatches only an OSError. Uninitialized optional fields are
    # None; reading an unset characters_written is an AttributeError.
    if index == _OS_FIELD_WRITTEN and _os_error_written_is_set(error) == 0:
        py_raise_owned(py_exc_new(6, cstr("characters_written")))
        return null()
    if (load_i32(error, 12) & PY_FLAG_EXC_OS_PAYLOAD) == 0:
        value = global_load_ptr("py_None")
        py_incref(value)
        return value
    return py_unicode_error_get_field(error, index)


@c_abi_export("py_os_error_set_field")
def py_os_error_set_field(error, index: int, value) -> int:
    """Set payload field ``index``; NULL ``value`` unsets it, as ``del`` does."""
    if index == _OS_FIELD_WRITTEN and ptr_is_null(value) and _os_error_written_is_set(error) == 0:
        py_raise_owned(py_exc_new(6, cstr("characters_written")))
        return -1
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, value)
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    ok: int = _exc_ensure_record(borrowed, owned, 14)
    if ok != 0 and index == 0:
        source = ptr_add(borrowed, 8)
        if _type_of(pcc_gc_load_ptr(null(), source)) == PY_TYPE_TUPLE:
            pcc_py_gc_minor_graph_lock()
            pcc_gc_store_root(ptr_add(owned, 8), pcc_gc_load_ptr(null(), source))
            pcc_py_gc_minor_graph_unlock()
        else:
            store_ptr(owned, 8, py_tuple_from_splat(load_ptr(source, 0)))
            if ptr_is_null(load_ptr(owned, 8)):
                ok = 0
    if ok != 0 and index == _OS_FIELD_WRITTEN and ptr_is_null(value) == 0:
        ok = _os_error_written_object(ptr_add(borrowed, 8), ptr_add(owned, 8))
    if ok != 0:
        plan = stack_alloc(128)
        pcc_gc_store_ptr_plan_init(plan, null(), pcc_gc_backend())
        error = pcc_gc_load_ptr(null(), borrowed)
        py_gc_track(pcc_gc_load_ptr(error, ptr_add(error, 24)))
        pcc_py_gc_minor_graph_lock()
        error = pcc_gc_load_ptr(null(), borrowed)
        payload = pcc_gc_load_ptr(error, ptr_add(error, 24))
        replacement = pcc_gc_load_ptr(null(), ptr_add(borrowed, 8))
        if index == 0 or index == _OS_FIELD_WRITTEN:
            replacement = pcc_gc_load_ptr(null(), ptr_add(owned, 8))
        pcc_gc_store_ptr_plan_commit_locked(plan, payload, ptr_add(payload, PYTUPLEOBJECT_ITEMS_OFFSET + index * 8), replacement)
        pcc_py_gc_minor_graph_unlock()
        pcc_gc_store_ptr_plan_finish(plan)
    _unicode_finish(borrowed, owned, 0)
    return 0 if ok != 0 else -1


@c_abi_export("py_os_error_init")
def py_os_error_init(error, args) -> int:
    """Set the fields of ``error``, a native exception object, from the
    argument tuple as OSError does: errno and strerror are what the arguments
    give, a filename only replaces an earlier one when they have one. 0, or
    -1 with the exception set."""
    # FileNotFoundError's constructor reads the arguments without mapping the
    # errno to a class or taking a number for BlockingIOError's count.
    parsed = py_os_error_new(34, args)
    if ptr_is_null(parsed):
        return -1
    present: int = py_os_error_fields_present(parsed)
    status: int = 0
    index: int = 0
    while index < _OS_FIELD_WRITTEN and status == 0:
        given: int = 1 if index == 0 else (present >> index) & 1
        if given != 0:
            value = py_os_error_get_field(parsed, index)
            status = py_os_error_set_field(error, index, value)
            py_decref(value)
        elif index < 3:
            status = py_os_error_set_field(error, index, null())
        index = index + 1
    if status == 0 and (present >> _OS_FIELD_WINERROR) & 1 != 0:
        value = py_os_error_get_field(parsed, _OS_FIELD_WINERROR)
        status = py_os_error_set_field(error, _OS_FIELD_WINERROR, value)
        py_decref(value)
    py_decref(parsed)
    return status


@c_abi_export("py_os_error_fields_present")
def py_os_error_fields_present(error) -> int:
    """A bit for each field that the record of ``error`` has set, a unicode
    error's as well."""
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), borrowed)
    payload = pcc_gc_load_ptr(error, ptr_add(error, 24))
    present: int = 0
    index: int = 1
    while index < _OS_PAYLOAD_FIELDS:
        if ptr_is_null(pcc_gc_load_ptr(payload, ptr_add(payload, PYTUPLEOBJECT_ITEMS_OFFSET + index * 8))) == 0:
            present = present | (1 << index)
        index = index + 1
    pcc_py_gc_minor_graph_unlock()
    pcc_gc_frame_leave(borrowed)
    return present


# Projection views reuse the named two-borrowed/eight-owned payload frames.
# Their output slot is a NEW owner; the legacy argument must stay independently
# owned across allocation, publication by another setter, and tuple assembly.
_EXC_PROJECT_RESULT = 0
_EXC_PROJECT_ARGUMENT = 8
_EXC_PROJECT_ARGS = 1
_EXC_PROJECT_VALUE = 2


def _exc_project_new(error, projection: int):
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, null())
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    legacy_args: int = 0
    pcc_py_gc_minor_graph_lock()
    error = pcc_gc_load_ptr(null(), borrowed)
    flags: int = load_i32(error, 12)
    message = pcc_gc_load_ptr(error, ptr_add(error, 24))
    structured: int = flags & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)
    args_tuple: int = flags & PY_FLAG_EXC_ARGS_TUPLE
    if projection == _EXC_PROJECT_ARGS:
        if structured != 0:
            args = pcc_gc_load_ptr(message, ptr_add(message, PYTUPLEOBJECT_ITEMS_OFFSET))
            py_incref(args)
            store_ptr(owned, _EXC_PROJECT_RESULT, args)
        elif args_tuple != 0:
            py_incref(message)
            store_ptr(owned, _EXC_PROJECT_RESULT, message)
        else:
            # Retain this exact logical argument before releasing the lease.
            # Reloading error.message after allocation could read a new record.
            py_incref(message)
            store_ptr(owned, _EXC_PROJECT_ARGUMENT, message)
            legacy_args = 1
    elif structured == 0:
        if args_tuple != 0:
            message = pcc_gc_load_ptr(message, ptr_add(message, PYTUPLEOBJECT_ITEMS_OFFSET))
        if ptr_is_null(message):
            message = global_load_ptr("py_None")
        py_incref(message)
        store_ptr(owned, _EXC_PROJECT_RESULT, message)
    pcc_py_gc_minor_graph_unlock()
    if legacy_args != 0:
        count: int = 0 if ptr_is_null(pcc_gc_load_ptr(null(), ptr_add(owned, _EXC_PROJECT_ARGUMENT))) else 1
        store_ptr(owned, _EXC_PROJECT_RESULT, py_tuple_new(count))
        if count != 0 and ptr_is_null(load_ptr(owned, _EXC_PROJECT_RESULT)) == 0:
            _unicode_tuple_put(owned, _EXC_PROJECT_RESULT, 0, _EXC_PROJECT_ARGUMENT)
    success: int = 0 if ptr_is_null(load_ptr(owned, _EXC_PROJECT_RESULT)) else 1
    return _unicode_finish(borrowed, owned, success)


@c_abi_export("py_exc_get_args")
def py_exc_get_args(error):
    return _exc_project_new(error, _EXC_PROJECT_ARGS)


@c_abi_export("py_exc_get_legacy_value")
def py_exc_get_legacy_value(error):
    # NULL denotes an attribute miss for structured payloads. An unstructured
    # no-argument error returns a NEW None, preserving the legacy value API.
    return _exc_project_new(error, _EXC_PROJECT_VALUE)


# Offsets in the two-borrowed/eight-owned frames of the setter below.
_SET_ARGS_TUPLE = 8
_SET_ARGS_ITEM = 16


@c_abi_export("py_exc_set_args")
def py_exc_set_args(error, value) -> int:
    """``error.args = value``: CPython keeps ``tuple(value)``.

    A structured payload keeps args in its record. Otherwise the slot holds
    NULL for no argument and the argument itself for one, as py_exc_new
    leaves them, and the whole tuple for more, marked PY_FLAG_EXC_ARGS_TUPLE.
    The slot and the bit change together under the graph lock, where every
    reader takes them.
    """
    flags: int = load_i32(error, 12)
    if (flags & PY_FLAG_EXC_UNICODE_PAYLOAD) != 0:
        return py_unicode_error_set_field(error, 0, value)
    if (flags & PY_FLAG_EXC_OS_PAYLOAD) != 0:
        return py_os_error_set_field(error, 0, value)
    borrowed = stack_alloc(16)
    store_ptr(borrowed, 0, error)
    store_ptr(borrowed, 8, value)
    pcc_gc_frame_enter(global_addr("pcc_unicode_borrowed_map"), borrowed)
    owned = stack_alloc(64)
    memset(owned, 0, 64)
    pcc_gc_frame_enter(global_addr("pcc_unicode_owned_map"), owned)
    ok: int = 1
    source = ptr_add(borrowed, 8)
    if _type_of(pcc_gc_load_ptr(null(), source)) == PY_TYPE_TUPLE:
        pcc_py_gc_minor_graph_lock()
        pcc_gc_store_root(ptr_add(owned, _SET_ARGS_TUPLE), pcc_gc_load_ptr(null(), source))
        pcc_py_gc_minor_graph_unlock()
    else:
        store_ptr(owned, _SET_ARGS_TUPLE, py_tuple_from_splat(load_ptr(source, 0)))
        if ptr_is_null(load_ptr(owned, _SET_ARGS_TUPLE)):
            ok = 0
    count: int = 0
    if ok != 0:
        count = py_tuple_len(load_ptr(owned, _SET_ARGS_TUPLE))
        if count == 1:
            store_ptr(owned, _SET_ARGS_ITEM, py_tuple_get(load_ptr(owned, _SET_ARGS_TUPLE), 0))
            if ptr_is_null(load_ptr(owned, _SET_ARGS_ITEM)):
                ok = 0
    if ok != 0:
        plan = stack_alloc(128)
        pcc_gc_store_ptr_plan_init(plan, null(), pcc_gc_backend())
        pcc_py_gc_minor_graph_lock()
        error = pcc_gc_load_ptr(null(), borrowed)
        replacement = null()
        if count == 1:
            replacement = pcc_gc_load_ptr(null(), ptr_add(owned, _SET_ARGS_ITEM))
        elif count > 1:
            replacement = pcc_gc_load_ptr(null(), ptr_add(owned, _SET_ARGS_TUPLE))
        pcc_gc_store_ptr_plan_commit_locked(plan, error, ptr_add(error, 24), replacement)
        if count > 1:
            atomic_rmw_i32("or", error, 12, PY_FLAG_EXC_ARGS_TUPLE, "relaxed")
        else:
            atomic_rmw_i32("and", error, 12, ~PY_FLAG_EXC_ARGS_TUPLE, "relaxed")
        pcc_py_gc_minor_graph_unlock()
        # The displaced argument may run a finalizer: release it unlocked.
        pcc_gc_store_ptr_plan_finish(plan)
    _unicode_finish(borrowed, owned, 0)
    return 0 if ok != 0 else -1
