"""Owned Python recursion accounting for active native function calls.

The shared limit is enforced against thread-local active depth. Frontends must
pair each successful enter with exactly one leave, including exceptional exits.
Suspended generators do not consume active depth; resume activations do.
Runtime substrate functions must not recursively enter this guard themselves.
An entry is also where the main thread runs waiting signal handlers.

The same pair keeps the thread's chain of active Python frames, which
``sys._getframe`` walks. A compiled activation passes a three-word record in
its own native frame: word 0 is the line it is executing, word 1 links the
previous top, word 2 is the static descriptor of the code
(``PCC_FRAME_DESC_*`` below). The activation itself stores the line, before
a call that can run Python code; 0 is no line yet. Module bodies link a
record with ``py_frame_push``/``py_frame_pop``, which never count toward the
recursion limit. Activations are strictly nested on each thread: a parked
virtual thread has already returned from every resume activation.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PYOBJECTHEADER_REFCOUNT_OFFSET

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_load_i32,
    atomic_store_i32,
    cstr,
    define_global_i32,
    define_global_ptr_null,
    define_thread_local_i64_block,
    global_addr,
    int_to_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    store_i64,
    store_ptr,
)


py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_signal_poll = extern("py_signal_poll", (), c_int64)

define_global_i32("pcc_py_recursion_limit", 1000)
# What a function entry compares its depth with: the limit, or 0 while a
# signal waits for its Python handler (freestanding_signal_flags).
define_global_i32("pcc_py_recursion_entry_limit", 1000)
# This thread's innermost frame record and its count of active entries.
define_thread_local_i64_block("pcc_py_frame_state", 2)
_STATE_TOP = 0
_STATE_DEPTH = 8

strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)

# Frame record words and descriptor fields. The codegen emits descriptors as
# constant {module, name, qualname, filename, firstlineno, flags} structs.
_FRAME_RECORD_LINE = 0
_FRAME_RECORD_BACK = 8
_FRAME_RECORD_DESC = 16
PCC_FRAME_DESC_MODULE = 0
PCC_FRAME_DESC_NAME = 8
PCC_FRAME_DESC_QUALNAME = 16
PCC_FRAME_DESC_FILENAME = 24
PCC_FRAME_DESC_FIRSTLINENO = 32
PCC_FRAME_DESC_FLAGS = 40
# The record belongs to a module body: f_locals is the module namespace.
PCC_FRAME_FLAG_MODULE = 1


def _frame_link(state, record, descriptor) -> None:
    store_i64(record, _FRAME_RECORD_LINE, 0)
    store_ptr(record, _FRAME_RECORD_BACK, load_ptr(state, _STATE_TOP))
    store_ptr(record, _FRAME_RECORD_DESC, descriptor)
    store_ptr(state, _STATE_TOP, record)


# Registered per-module tables {module __name__, count, descriptors[count]},
# linked through malloc'd {table, next} nodes. Module bodies register while
# they initialize, which the compiled-module registry already serializes.
define_global_ptr_null("pcc_py_frame_code_tables")
PCC_FRAME_TABLE_MODULE = 0
PCC_FRAME_TABLE_COUNT = 8
PCC_FRAME_TABLE_DESCRIPTORS = 16


@c_abi_export("py_frame_code_register")
def py_frame_code_register(table) -> None:
    """Make a module's function descriptors findable by py_frame_code_find.
    Registering the same table again changes nothing."""
    head_address = global_addr("pcc_py_frame_code_tables")
    node = load_ptr(head_address, 0)
    while not ptr_is_null(node):
        if ptr_eq(load_ptr(node, 0), table):
            return
        node = load_ptr(node, 8)
    node = malloc(16)
    if ptr_is_null(node):
        # Code objects then only lack file and line metadata.
        return
    store_ptr(node, 0, table)
    store_ptr(node, 8, load_ptr(head_address, 0))
    store_ptr(head_address, 0, node)


@c_abi_export("py_frame_code_find")
def py_frame_code_find(module_name, qualname):
    """The descriptor of the function ``qualname`` defined in the module
    whose ``__name__`` is ``module_name`` (C strings), or NULL."""
    if ptr_is_null(module_name) or ptr_is_null(qualname):
        return null()
    node = load_ptr(global_addr("pcc_py_frame_code_tables"), 0)
    while not ptr_is_null(node):
        table = load_ptr(node, 0)
        if strcmp(load_ptr(table, PCC_FRAME_TABLE_MODULE), module_name) == 0:
            count: int = load_i64(table, PCC_FRAME_TABLE_COUNT)
            index: int = 0
            while index < count:
                desc = load_ptr(ptr_add(table, PCC_FRAME_TABLE_DESCRIPTORS), index * 8)
                if strcmp(load_ptr(desc, PCC_FRAME_DESC_QUALNAME), qualname) == 0:
                    return desc
                index = index + 1
        node = load_ptr(node, 8)
    return null()


@c_abi_export("py_frame_top")
def py_frame_top():
    """The innermost active frame record of this thread, or NULL."""
    return load_ptr(global_addr("pcc_py_frame_state"), _STATE_TOP)


@c_abi_export("py_frame_push")
def py_frame_push(record, descriptor) -> None:
    _frame_link(global_addr("pcc_py_frame_state"), record, descriptor)


@c_abi_export("py_frame_pop")
def py_frame_pop(record) -> None:
    store_ptr(global_addr("pcc_py_frame_state"), _STATE_TOP, load_ptr(record, _FRAME_RECORD_BACK))


@c_abi_export("py_sys_getrecursionlimit")
def py_sys_getrecursionlimit() -> int:
    return atomic_load_i32(global_addr("pcc_py_recursion_limit"), 0, "acquire")


@c_abi_export("py_sys_getrefcount")
def py_sys_getrefcount(value) -> int:
    """The references to ``value``; an immediate int counts as immortal."""
    if is_tagged_int(value):
        return 0xFFFFFFFF
    return load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)


@c_abi_export("py_recursion_depth")
def py_recursion_depth() -> int:
    return load_i64(global_addr("pcc_py_frame_state"), _STATE_DEPTH)


@c_abi_export("py_recursion_entry_limit_publish")
def py_recursion_entry_limit_publish() -> None:
    """Let function entries compare with the limit unless a signal waits."""
    entry_limit = global_addr("pcc_py_recursion_entry_limit")
    limit: int = atomic_load_i32(global_addr("pcc_py_recursion_limit"), 0, "acquire")
    atomic_store_i32(entry_limit, 0, limit, "release")
    # A signal that arrived before the store set the entry limit to 0.
    if atomic_load_i32(global_addr("pcc_signal_pending"), 0, "acquire") != 0:
        atomic_store_i32(entry_limit, 0, 0, "release")


def _entry_refused(depth: int) -> int:
    """Run waiting signal handlers; 1 with an exception when entry must fail."""
    if py_signal_poll() != 0:
        return 1
    if depth < atomic_load_i32(global_addr("pcc_py_recursion_limit"), 0, "acquire"):
        return 0
    # 56 is the owned exception ABI's RecursionError code.
    py_raise_owned(py_exc_new(56, cstr("maximum recursion depth exceeded")))
    return 1


@c_abi_export("py_recursion_enter")
def py_recursion_enter(record, descriptor) -> int:
    """Enter one Python activation; a NULL record only counts depth.

    0 with an exception when the entry is refused. Otherwise the address of
    this thread's frame state, which py_recursion_leave takes back: an
    activation enters and leaves on one thread, so only its entry has to
    find the thread-local words."""
    state = global_addr("pcc_py_frame_state")
    depth: int = load_i64(state, _STATE_DEPTH)
    limit: int = atomic_load_i32(global_addr("pcc_py_recursion_entry_limit"), 0, "acquire")
    if depth >= limit:
        if _entry_refused(depth) != 0:
            return 0
    store_i64(state, _STATE_DEPTH, depth + 1)
    if not ptr_is_null(record):
        _frame_link(state, record, descriptor)
    return ptr_to_int(state)


@c_abi_export("py_recursion_leave")
def py_recursion_leave(record, entered: int) -> None:
    if entered == 0:
        return
    state = int_to_ptr(entered)
    if not ptr_is_null(record):
        store_ptr(state, _STATE_TOP, load_ptr(record, _FRAME_RECORD_BACK))
    depth: int = load_i64(state, _STATE_DEPTH)
    if depth <= 0:
        py_raise_owned(py_exc_new(7, cstr("pcc recursion: leave without an active entry")))
        return
    store_i64(state, _STATE_DEPTH, depth - 1)


@c_abi_export("py_sys_setrecursionlimit")
def py_sys_setrecursionlimit(limit: int) -> int:
    """Raw ABI setter; public Python callers also need index conversion."""
    if limit > 2147483647 or limit < -2147483648:
        py_raise_owned(py_exc_new(15, cstr("Python int too large to convert to C int")))
        return 0
    if limit <= 0:
        py_raise_owned(py_exc_new(2, cstr("recursion limit must be greater or equal than 1")))
        return 0
    depth: int = load_i64(global_addr("pcc_py_frame_state"), _STATE_DEPTH)
    if limit <= depth:
        py_raise_owned(py_exc_new(56, cstr("cannot set the recursion limit below the current recursion depth")))
        return 0
    atomic_store_i32(global_addr("pcc_py_recursion_limit"), 0, limit, "release")
    py_recursion_entry_limit_publish()
    return 1
