"""pcc-native extension loading authored in pcc-Python.

The loaded artifact still implements pcc's generated C-API shim ABI.  This
module owns discovery, load-once registration, parent ordering, PEP 489 exec
ordering, and failure cleanup without a hand-written C loader object.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import C_POINTER_SIZE

from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    access,
    atomic_cas_i64,
    atomic_load_i64,
    atomic_store_i64,
    calloc,
    cstr,
    define_global_ptr_null,
    define_global_i32,
    global_addr,
    memset,
    dynamic_library_open_global,
    dynamic_library_symbol,
    free,
    global_load_ptr,
    global_store_ptr,
    int_to_ptr,
    load_i8,
    load_ptr,
    malloc,
    memcpy,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
    strlen,
    target_sys_platform,
)

pcc_extension_call_ptr0 = extern("pcc_extension_call_ptr0", (c_ptr,), c_ptr)


py_compiled_module_ensure_parent_packages = extern(
    "py_compiled_module_ensure_parent_packages", (c_ptr,), c_int32
)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)
py_sys_modules_publish = extern("py_sys_modules_publish", (c_ptr, c_ptr), c_int64)
py_sys_modules_finish_import = extern("py_sys_modules_finish_import", (c_ptr, c_ptr), c_ptr)
py_sys_modules_rollback = extern("py_sys_modules_rollback", (c_ptr,), c_void)
py_sys_modules_owner_finish = extern("py_sys_modules_owner_finish", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_capi_module_from_def = extern("pcc_capi_module_from_def", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_type_ready = extern("pcc_capi_type_type_ready", (), c_void)
pcc_capi_fork_ready = extern("pcc_capi_fork_ready", (), c_void)
pcc_capi_publish_exceptions = extern("pcc_capi_publish_exceptions", (), c_int32)
pcc_capi_publish_linked_classes = extern("pcc_capi_publish_linked_classes", (), c_int32)
pcc_capi_module_single_phase_done = extern("pcc_capi_module_single_phase_done", (c_ptr,), c_void)
pcc_capi_module_run_exec_slots = extern(
    "pcc_capi_module_run_exec_slots", (c_ptr, c_ptr), c_int32
)
pcc_capi_module_spec = extern("pcc_capi_module_spec", (c_ptr, c_ptr), c_ptr)
pcc_capi_module_run_slots = extern("pcc_capi_module_run_slots", (c_ptr,), c_int32)
PyModule_FromSlotsAndSpec = extern("PyModule_FromSlotsAndSpec", (c_ptr, c_ptr), c_ptr)
pcc_capi_state_attach_module = extern("pcc_capi_state_attach_module", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
py_package_site_snapshot = extern("py_package_site_snapshot", (), c_ptr)
py_package_site_next = extern("py_package_site_next", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
pcc_platform_write = extern("pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64)
dlerror = extern("dlerror", (), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
PyObject_GetAttrString = extern("PyObject_GetAttrString", (c_ptr, c_ptr), c_ptr)
PyObject_SetAttrString = extern("PyObject_SetAttrString", (c_ptr, c_ptr, c_ptr), c_int32)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)
py_import_system_started = extern("py_import_system_started", (), c_int64)
py_compiled_module_import_by_name = extern("py_compiled_module_import_by_name", (c_ptr,), c_ptr)
py_module_attr_store = extern("py_module_attr_store", (c_ptr, c_ptr, c_ptr), c_int64)
py_module_attr_get = extern("py_module_attr_get", (c_ptr, c_ptr), c_ptr)


# Shared with py_sys_modules_owner_*: each published pointer owns one ref.
_MI_TEMP = 0
_MI_CREATOR = 1
_MI_AUX = 2
_MI_ERROR = 3
_MI_OUTPUT = 4
_MI_CACHE = 5
_MI_COUNT = 6
define_global_i32("pcc_extension_module_frame_map", _MI_COUNT)

define_global_ptr_null("pcc_extension_modules")
define_global_ptr_null("pcc_extension_code_owners")
# Admitted dynamic images are independent of importable code owners.
# A failed PyInit symbol lookup must not make its directory an import site.
define_global_ptr_null("pcc_extension_image_owners")
define_global_ptr_null("pcc_linked_extensions")


def _cstr_equal(left, right) -> int:
    if ptr_is_null(left) != 0 or ptr_is_null(right) != 0:
        if ptr_is_null(left) != 0 and ptr_is_null(right) != 0:
            return 1
        return 0
    index: int = 0
    while True:
        a: int = load_i8(left, index) & 255
        b: int = load_i8(right, index) & 255
        if a != b:
            return 0
        if a == 0:
            return 1
        index = index + 1
    return 0


def _duplicate_cstr(value):
    if ptr_is_null(value) != 0:
        value = cstr("")
    size: int = strlen(value) + 1
    copy = malloc(size)
    if ptr_is_null(copy) != 0:
        return null()
    memcpy(copy, value, size)
    return copy


def _debug_enabled() -> int:
    value = pcc_platform_getenv(cstr("PCC_DEBUG_EXT_IMPORT"))
    if ptr_is_null(value) != 0 or load_i8(value, 0) == 0:
        return 0
    return 1


def _write_stderr(value) -> None:
    if ptr_is_null(value) == 0:
        pcc_platform_write(2, value, strlen(value))


def _debug_event(event, module_name, path) -> None:
    if _debug_enabled() == 0:
        return
    _write_stderr(cstr("[ext-import] "))
    _write_stderr(event)
    _write_stderr(cstr(" name="))
    _write_stderr(module_name)
    if ptr_is_null(path) == 0:
        _write_stderr(cstr(" path="))
        _write_stderr(path)
    _write_stderr(cstr("\n"))


def _find_linked_extension_from(node, module_name):
    while not ptr_is_null(node):
        if _cstr_equal(load_ptr(node, 0), module_name) != 0:
            return load_ptr(node, 8)
        node = load_ptr(node, 16)
    return null()


@c_abi_typed_export("pcc_register_linked_extension", "i32", ("ptr", "ptr"))
def pcc_register_linked_extension(module_name, init) -> int:
    # Only an embedding executable can register its already-linked PyInit.
    # Names and nodes are copied, published once, and retained for the process.
    if ptr_is_null(module_name) or ptr_is_null(init) or load_i8(module_name, 0) == 0:
        return -1
    slot = global_addr("pcc_linked_extensions")
    head: int = atomic_load_i64(slot, 0, "acquire")
    existing = _find_linked_extension_from(int_to_ptr(head), module_name)
    if not ptr_is_null(existing):
        return 0 if ptr_eq(existing, init) else -1
    node = malloc(24)
    if ptr_is_null(node):
        return -1
    name = _duplicate_cstr(module_name)
    if ptr_is_null(name):
        free(node)
        return -1
    store_ptr(node, 0, name)
    store_ptr(node, 8, init)
    while True:
        store_ptr(node, 16, int_to_ptr(head))
        observed: int = atomic_cas_i64(
            slot, 0, head, ptr_to_int(node), "acq_rel", "acquire"
        )
        if observed == head:
            return 0
        head = observed
        existing = _find_linked_extension_from(int_to_ptr(head), module_name)
        if not ptr_is_null(existing):
            free(name)
            free(node)
            return 0 if ptr_eq(existing, init) else -1
    return -1


def _find_code_owner(module_name):
    # A node's name, handle and link are immutable after release publication;
    # nodes live for the process.
    owner = int_to_ptr(atomic_load_i64(
        global_addr("pcc_extension_code_owners"), 0, "acquire"
    ))
    while not ptr_is_null(owner):
        if _cstr_equal(load_ptr(owner, 0), module_name) != 0:
            return owner
        owner = load_ptr(owner, 16)
    return null()


def _find_retained_extension_image(path):
    # Image records never retire. Acquire the immutable path/handle/link.
    image = int_to_ptr(atomic_load_i64(
        global_addr("pcc_extension_image_owners"), 0, "acquire"
    ))
    while not ptr_is_null(image):
        if _cstr_equal(load_ptr(image, 0), path) != 0:
            return load_ptr(image, 8)
        image = load_ptr(image, 16)
    return null()


def _open_retained_extension_image(path):
    image = _find_retained_extension_image(path)
    if not ptr_is_null(image):
        return image

    # Allocate the whole retention record before dlopen can run a
    # constructor that publishes an image's managed objects or C types.
    owner = malloc(24)
    if ptr_is_null(owner):
        _runtime_error(cstr("native extension import failed"), cstr("code ownership allocation failed"))
        return null()
    origin = _duplicate_cstr(path)
    if ptr_is_null(origin):
        free(owner)
        _runtime_error(cstr("native extension import failed"), cstr("code ownership allocation failed"))
        return null()
    handle = dynamic_library_open_global(path)
    if ptr_is_null(handle):
        _runtime_error(cstr("dlopen failed"), dlerror())
        free(origin)
        free(owner)
        return null()

    # The successful handle owns the mapped image for process lifetime.
    # There is no fallible allocation after the constructor exposure.
    # Concurrent openers may publish multiple owned handle references;
    # CAS preserves every such reference, even if their paths coincide.
    store_ptr(owner, 0, origin)
    store_ptr(owner, 8, handle)
    slot = global_addr("pcc_extension_image_owners")
    previous: int = atomic_load_i64(slot, 0, "acquire")
    while True:
        store_ptr(owner, 16, int_to_ptr(previous))
        observed: int = atomic_cas_i64(
            slot, 0, previous, ptr_to_int(owner), "acq_rel", "acquire"
        )
        if observed == previous:
            break
        previous = observed
    return handle


def _retain_extension_code(module_name, handle, path) -> int:
    # PyInit may publish methods, exception classes, or partial modules before
    # failing. Their machine code/data outlives cache removal. Retain the DSO
    # for process lifetime, independently of any strong module reference.
    # Node: name@0, handle@8, next@16, initialized@24 (0 until PyInit returns,
    # then 1 for a module and 2 for a definition; see _made_its_only_module),
    # path@32 (NULL for an extension linked into the program; see
    # _path_beside_extensions).
    owner = malloc(40)
    if ptr_is_null(owner):
        return -1
    name = _duplicate_cstr(module_name)
    if ptr_is_null(name):
        free(owner)
        return -1
    origin = null()
    if not ptr_is_null(path):
        origin = _duplicate_cstr(path)
        if ptr_is_null(origin):
            free(name)
            free(owner)
            return -1
    store_ptr(owner, 0, name)
    store_ptr(owner, 8, handle)
    store_i64(owner, 24, 0)
    store_ptr(owner, 32, origin)
    # Different modules may finish preparation concurrently. A plain head
    # store loses one ownership record. Publish fully initialized immutable
    # nodes with CAS; there is no removal/reuse and therefore no ABA reclamation.
    # This protects ownership publication, not same-module PyInit ordering.
    slot = global_addr("pcc_extension_code_owners")
    previous: int = atomic_load_i64(slot, 0, "acquire")
    while True:
        store_ptr(owner, 16, int_to_ptr(previous))
        observed: int = atomic_cas_i64(
            slot, 0, previous, ptr_to_int(owner), "acq_rel", "acquire"
        )
        if observed == previous:
            break
        previous = observed
    return 0


def _made_its_only_module(module_name) -> int:
    # A PyInit that returned its finished module made the only one: pcc cannot
    # rebuild a deleted module from it. One that returned a definition makes
    # another module, and one that returned NULL initialized nothing, so the
    # next import calls either again, as CPython does. Concurrent attempts may
    # publish two nodes for one name; every match counts.
    owner = int_to_ptr(atomic_load_i64(
        global_addr("pcc_extension_code_owners"), 0, "acquire"
    ))
    while not ptr_is_null(owner):
        if _cstr_equal(load_ptr(owner, 0), module_name) != 0:
            if atomic_load_i64(owner, 24, "acquire") == 1:
                return 1
        owner = load_ptr(owner, 16)
    return 0


def _mark_code_owner_initialized(module_name, result: int) -> None:
    owner = int_to_ptr(atomic_load_i64(
        global_addr("pcc_extension_code_owners"), 0, "acquire"
    ))
    while not ptr_is_null(owner):
        if _cstr_equal(load_ptr(owner, 0), module_name) != 0:
            atomic_store_i64(owner, 24, result, "release")
        owner = load_ptr(owner, 16)


def _leaf(module_name):
    leaf = module_name
    cursor = module_name
    while load_i8(cursor, 0) != 0:
        if load_i8(cursor, 0) == 46:
            leaf = ptr_add(cursor, 1)
        cursor = ptr_add(cursor, 1)
    return leaf


def _init_symbol(module_name, prefix):
    leaf = _leaf(module_name)
    leaf_len: int = strlen(leaf)
    prefix_len: int = strlen(prefix)
    symbol = malloc(prefix_len + leaf_len + 1)
    if ptr_is_null(symbol) != 0:
        return null()
    memcpy(symbol, prefix, prefix_len)
    memcpy(ptr_add(symbol, prefix_len), leaf, leaf_len + 1)
    return symbol


def _slots_export(handle, module_name) -> c_ptr:
    """PyModExport_<name>, which gives the slots of a module, or NULL. It
    outranks PyInit_<name>."""
    symbol = _init_symbol(module_name, cstr("PyModExport_"))
    if ptr_is_null(symbol):
        return null()
    found = dynamic_library_symbol(handle, symbol)
    dlerror()
    free(symbol)
    return found


def _register(module_name, path, handle):
    node = calloc(1, 40)
    if ptr_is_null(node) != 0:
        return null()
    name_copy = _duplicate_cstr(module_name)
    path_copy = _duplicate_cstr(path)
    if ptr_is_null(name_copy) != 0 or ptr_is_null(path_copy) != 0:
        if ptr_is_null(name_copy) == 0:
            free(name_copy)
        if ptr_is_null(path_copy) == 0:
            free(path_copy)
        free(node)
        return null()
    store_ptr(node, 0, name_copy)
    store_ptr(node, 8, path_copy)
    store_ptr(node, 16, handle)
    store_ptr(node, 24, null())
    store_ptr(node, 32, global_load_ptr("pcc_extension_modules"))
    global_store_ptr("pcc_extension_modules", node)
    _debug_event(cstr("registered"), module_name, null())
    return node


def _unregister(node) -> None:
    previous = null()
    current = global_load_ptr("pcc_extension_modules")
    while ptr_is_null(current) == 0 and ptr_eq(current, node) == 0:
        previous = current
        current = load_ptr(current, 32)
    if ptr_eq(current, node) != 0:
        next_node = load_ptr(node, 32)
        if ptr_is_null(previous) != 0:
            global_store_ptr("pcc_extension_modules", next_node)
        else:
            store_ptr(previous, 32, next_node)
    py_sys_modules_rollback(load_ptr(node, 0))
    free(load_ptr(node, 0))
    free(load_ptr(node, 8))
    free(node)


def _runtime_error(prefix, detail):
    if ptr_is_null(prefix) != 0:
        prefix = cstr("native extension import failed")
    if ptr_is_null(detail) != 0:
        detail = cstr("")
    prefix_len: int = strlen(prefix)
    detail_len: int = strlen(detail)
    if prefix_len > 350:
        prefix_len = 350
    if detail_len > 350:
        detail_len = 350
    message = stack_alloc(704)
    memcpy(message, prefix, prefix_len)
    store_i8(message, prefix_len, 58)
    store_i8(message, prefix_len + 1, 32)
    memcpy(ptr_add(message, prefix_len + 2), detail, detail_len)
    store_i8(message, prefix_len + 2 + detail_len, 0)
    py_raise_owned(py_exc_new(7, message))
    return null()


def _native_extension_import_into(module_name, path, linked_init, slots) -> None:
    if (
        ptr_is_null(module_name) != 0
        or ptr_is_null(path) != 0
        or load_i8(module_name, 0) == 0
        or load_i8(path, 0) == 0
    ):
        _runtime_error(
            cstr("native extension import failed"),
            cstr("missing module name or path"),
        )
        return

    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(module_name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
        return
    if _made_its_only_module(module_name) != 0:
        _runtime_error(
            cstr("native extension reinitialization unavailable after sys.modules deletion"), module_name
        )
        return

    if py_compiled_module_ensure_parent_packages(module_name) != 0:
        return
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(module_name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
        return
    if _made_its_only_module(module_name) != 0:
        _runtime_error(cstr("native extension reinitialization unavailable after prior initialization attempt"), module_name)
        return

    if pcc_capi_publish_exceptions() != 0 or pcc_capi_publish_linked_classes() != 0:
        if py_err_occurred() == 0:
            _runtime_error(cstr("native extension import failed"), cstr("exception class initialization failed"))
        return
    if load_i8(target_sys_platform(), 0) != 119:
        pcc_capi_fork_ready()
    if load_i8(target_sys_platform(), 0) == 100 or load_i8(target_sys_platform(), 0) == 105:
        # On Darwin a C extension starts threads without this runtime's word
        # (freestanding_process_threads.py), linked or loaded.
        store_i32(global_addr("pcc_counts_alone"), 0, 0)
        store_i32(global_addr("pcc_one_runs"), 0, 0)
        store_i32(global_addr("pcc_sole_thread"), 0, -1)
    handle = null()
    export = null()
    init = linked_init
    if ptr_is_null(init):
        # Constructors run inside dlopen, before module/type registries exist.
        # A managed executable's young-root proof ends before that first foreign
        # instruction, even if the import later fails or unloads its module.
        handle = _open_retained_extension_image(path)
        if ptr_is_null(handle) != 0:
            return

        export = _slots_export(handle, module_name)
        symbol = _init_symbol(module_name, cstr("PyInit_"))
        if ptr_is_null(symbol) != 0:
            _runtime_error(
                cstr("native extension import failed"), cstr("out of memory")
            )
            return
        dlerror()
        init = dynamic_library_symbol(handle, symbol)
        symbol_error = dlerror()
        if ptr_is_null(export) == 0 or ptr_is_null(symbol_error) != 0 and ptr_is_null(init) == 0:
            free(symbol)
        else:
            if ptr_is_null(symbol_error) != 0:
                symbol_error = symbol
            # Materialize the diagnostic while both the fallback symbol and
            # loader-owned error text still have valid storage.
            _runtime_error(cstr("dlsym failed"), symbol_error)
            free(symbol)
            return

    # Keep the code-owner lifecycle identical for static and dynamic modules.
    # A static initializer has process lifetime and needs no library handle.
    origin = null()
    if ptr_is_null(linked_init):
        origin = path
    if ptr_is_null(_find_code_owner(module_name)) and _retain_extension_code(module_name, handle, origin) != 0:
        _runtime_error(cstr("native extension import failed"), cstr("code ownership allocation failed"))
        return
    # An extension may read type's own slots straight from &PyType_Type.
    pcc_capi_type_type_ready()
    if not ptr_is_null(export):
        _import_slots(export, module_name, path, handle, slots)
        return
    module = pcc_extension_call_ptr0(init)
    if ptr_is_null(module) != 0:
        if py_err_occurred() == 0:
            _runtime_error(cstr("native extension init failed"), module_name)
            return
        return
    # The PyInit result is a union of managed module and raw PyModuleDef.
    # Classify by the ABI marker with inline loads before any polling call;
    # raw definitions must never enter a managed root or lease.
    definition = null()
    if ptr_eq(load_ptr(module, 0), global_addr("pcc_capi_moduledef_marker")):
        definition = module
        _mark_code_owner_initialized(module_name, 2)
    else:
        _mark_code_owner_initialized(module_name, 1)
        store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, module)
        pcc_capi_module_single_phase_done(module)
    # A creator can retain the spec. Keep that same object rooted through
    # attribute initialization and execution, including failed imports.
    store_ptr(slots, _MI_AUX * C_POINTER_SIZE, pcc_capi_module_spec(module_name, origin))
    if ptr_is_null(load_ptr(slots, _MI_AUX * C_POINTER_SIZE)):
        return
    if not ptr_is_null(definition):
        store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE,
                  pcc_capi_module_from_def(definition, module_name, load_ptr(slots, _MI_AUX * C_POINTER_SIZE)))
    if ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) or py_err_occurred():
        if py_err_occurred() == 0:
            _runtime_error(cstr("native extension exec failed"), module_name)
            return
        return
    _set_import_attributes(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), module_name, origin,
                           load_ptr(slots, _MI_AUX * C_POINTER_SIZE))
    node = _register(module_name, path, handle)
    if ptr_is_null(node):
        _runtime_error(cstr("native extension import failed"), cstr("out of memory"))
        return
    if py_sys_modules_publish(module_name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) != 0:
        _unregister(node)
        return
    if ptr_is_null(definition):
        # Single-phase init finished: PyState_FindModule may now return it.
        pcc_capi_state_attach_module(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))
    if not ptr_is_null(definition):
        _debug_event(cstr("exec-begin"), module_name, null())
        if pcc_capi_module_run_exec_slots(definition, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) != 0:
            _unregister(node)
            if py_err_occurred() == 0:
                _runtime_error(cstr("native extension exec failed"), module_name)
                return
            return
    # Completion takes a separate reference; the active creator stays rooted
    # even when a callback deletes/replaces its public cache entry.
    py_incref(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_finish_import(module_name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)))


def _import_slots(export, module_name, path, handle, slots) -> None:
    """Import a module that its PySlot array describes (PEP 793)."""
    table = pcc_extension_call_ptr0(export)
    if ptr_is_null(table):
        if py_err_occurred() == 0:
            _runtime_error(cstr("native extension init failed"), module_name)
        return
    if py_err_occurred() != 0:
        return
    store_ptr(slots, _MI_AUX * C_POINTER_SIZE, pcc_capi_module_spec(module_name, path))
    if ptr_is_null(load_ptr(slots, _MI_AUX * C_POINTER_SIZE)):
        return
    _mark_code_owner_initialized(module_name, 2)
    store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE,
              PyModule_FromSlotsAndSpec(table, load_ptr(slots, _MI_AUX * C_POINTER_SIZE)))
    if ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)):
        return
    _set_import_attributes(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), module_name, path,
                           load_ptr(slots, _MI_AUX * C_POINTER_SIZE))
    node = _register(module_name, path, handle)
    if ptr_is_null(node):
        _runtime_error(cstr("native extension import failed"), cstr("out of memory"))
        return
    if (py_sys_modules_publish(module_name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) != 0
            or pcc_capi_module_run_slots(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) != 0):
        _unregister(node)
        return
    py_incref(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_finish_import(module_name, load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)))


def _set_import_attributes(module, module_name, origin, spec) -> None:
    """importlib's _init_module_attrs: an extension module's __file__ is its
    spec's origin, the shared library it was loaded from, and __package__ the
    package its name lies in, unless the module already set one. It runs
    after creation (after PyInit, for single-phase init) and before the exec
    slots, as module_from_spec does."""
    if PyObject_SetAttrString(module, cstr("__spec__"), spec) != 0:
        py_clear_exception()
    package: int = strlen(module_name) - 1
    while package > 0 and load_i8(module_name, package) != 46:
        package = package - 1
    if package > 0:
        _qualify_module_name(module, module_name, ptr_add(module_name, package + 1))
    if not ptr_is_null(origin):
        _set_module_text(module, cstr("__file__"), origin, strlen(origin))
    if package < 0:
        package = 0
    _set_module_text(module, cstr("__package__"), module_name, package)


def _qualify_module_name(module, module_name, last) -> None:
    """A single-phase definition names its module without the package."""
    current = PyObject_GetAttrString(module, cstr("__name__"))
    if ptr_is_null(current):
        py_clear_exception()
        return
    text = PyUnicode_AsUTF8(current)
    short: int = 0
    if ptr_is_null(text):
        py_clear_exception()
    elif _cstr_equal(text, last) != 0:
        short = 1
    py_decref(current)
    if short != 0:
        _store_module_text(module, cstr("__name__"), module_name, strlen(module_name))


def _store_module_text(module, attribute, value, length: int) -> None:
    """A module that refuses the attribute is imported anyway, as importlib
    ignores the AttributeError."""
    text = py_str_new(value, length)
    if ptr_is_null(text):
        py_clear_exception()
        return
    if PyObject_SetAttrString(module, attribute, text) != 0:
        py_clear_exception()
    py_decref(text)


def _set_module_text(module, attribute, value, length: int) -> None:
    current = PyObject_GetAttrString(module, attribute)
    if not ptr_is_null(current):
        none: int = ptr_eq(current, global_load_ptr("py_None"))
        py_decref(current)
        if none == 0:
            return
    elif py_err_occurred() != 0:
        py_clear_exception()
    _store_module_text(module, attribute, value, length)


@c_abi_export("py_native_extension_import")
def py_native_extension_import(module_name, path):
    """What the statement ``import module_name`` gives for an extension the
    compiler found at ``path``: a NEW reference."""
    if py_import_system_started() == 0:
        return py_native_extension_load(module_name, path)
    # The finders of the import system learn where the file is.
    text = py_str_new(path, strlen(path))
    if ptr_is_null(text):
        return null()
    py_module_attr_store(cstr("<extension files>"), module_name, text)
    py_decref(text)
    if py_err_occurred() != 0:
        return null()
    return py_compiled_module_import_by_name(module_name)


@c_abi_export("py_native_extension_load")
def py_native_extension_load(module_name, path):
    """NEW module object of the extension file ``path``, made and run."""
    linked_init = null()
    if _cstr_equal(path, _linked_path()) != 0:
        linked_init = _linked_extension(module_name)
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_extension_module_frame_map"), slots)
    _native_extension_import_into(module_name, path, linked_init, slots)
    return py_sys_modules_owner_finish(slots)


def _module_relpath(module_name):
    if ptr_is_null(module_name) != 0 or load_i8(module_name, 0) == 0:
        return null()
    size: int = strlen(module_name)
    relative = malloc(size + 1)
    if ptr_is_null(relative) != 0:
        return null()
    index: int = 0
    while index < size:
        value: int = load_i8(module_name, index)
        if value == 46:
            value = 47
        store_i8(relative, index, value)
        index = index + 1
    store_i8(relative, size, 0)
    return relative


def _candidate_path(site, site_len: int, relative, extension):
    if (
        ptr_is_null(site) != 0
        or site_len <= 0
        or ptr_is_null(relative) != 0
        or ptr_is_null(extension) != 0
    ):
        return null()
    relative_len: int = strlen(relative)
    extension_len: int = strlen(extension)
    needs_slash: int = 1
    if load_i8(site, site_len - 1) == 47:
        needs_slash = 0
    total: int = site_len + needs_slash + relative_len + extension_len
    path = malloc(total + 1)
    if ptr_is_null(path) != 0:
        return null()
    memcpy(path, site, site_len)
    position: int = site_len
    if needs_slash != 0:
        store_i8(path, position, 47)
        position = position + 1
    memcpy(ptr_add(path, position), relative, relative_len)
    position = position + relative_len
    memcpy(ptr_add(path, position), extension, extension_len)
    position = position + extension_len
    store_i8(path, position, 0)
    return path


def _existing_candidate(site, site_len: int, relative, extension):
    """malloc'd path of an extension file in ``site``, or NULL."""
    path = _candidate_path(site, site_len, relative, extension)
    if not ptr_is_null(path) and access(path, 0) != 0:
        free(path)
        return null()
    return path


def _origin_site_length(name, path) -> int:
    """The length of ``site`` in path = site + name as a relative path +
    suffix, or -1 for a file that is not named after its module."""
    name_len: int = strlen(name)
    at: int = strlen(path) - name_len - 1
    while at > 0:
        if load_i8(path, at - 1) == 47 and load_i8(path, at + name_len) == 46:
            index: int = 0
            while index < name_len:
                wanted: int = load_i8(name, index)
                if wanted == 46:
                    wanted = 47
                if load_i8(path, at + index) != wanted:
                    break
                index = index + 1
            if index == name_len:
                return at
        at = at - 1
    return -1


def _path_beside_extensions(relative):
    """Look in the directories the program's extensions were loaded from.

    They are its import path: an extension module may import another by name
    before any Python code does, as Cython modules import the types they
    share. The file must have the suffix of the extension beside it.
    """
    owner = int_to_ptr(atomic_load_i64(
        global_addr("pcc_extension_code_owners"), 0, "acquire"
    ))
    while not ptr_is_null(owner):
        path = load_ptr(owner, 32)
        if not ptr_is_null(path):
            name = load_ptr(owner, 0)
            site_len: int = _origin_site_length(name, path)
            if site_len > 0:
                found = _existing_candidate(path, site_len, relative, ptr_add(path, site_len + strlen(name)))
                if not ptr_is_null(found):
                    return found
        owner = load_ptr(owner, 16)
    return null()


def _path_in_site(site, site_len: int, relative):
    found = _existing_candidate(site, site_len, relative, cstr(".so"))
    if ptr_is_null(found):
        found = _existing_candidate(site, site_len, relative, cstr(".dylib"))
    if ptr_is_null(found):
        found = _existing_candidate(site, site_len, relative, cstr(".pyd"))
    if ptr_is_null(found):
        found = _existing_candidate(site, site_len, relative, cstr(".dll"))
    return found


def _extension_path(module_name):
    """malloc'd path of the extension file of ``module_name``: in a package
    site or beside a loaded extension. NULL when there is none."""
    relative = _module_relpath(module_name)
    if ptr_is_null(relative):
        return null()
    found = null()
    cursor = stack_alloc(C_POINTER_SIZE)
    raw = py_package_site_snapshot()
    store_ptr(cursor, 0, raw)
    while not ptr_is_null(raw) and ptr_is_null(found):
        site = py_package_site_next(cursor)
        if ptr_is_null(site):
            break
        found = _path_in_site(py_str_utf8(site), py_str_byte_len(site), relative)
        py_decref(site)
    free(raw)
    if ptr_is_null(found) and not py_err_occurred():
        found = _path_beside_extensions(relative)
    free(relative)
    return found


@c_abi_export("py_native_extension_path")
def py_native_extension_path(module_name):
    """NEW str, the file of the extension module ``module_name``, or None:
    where the compiler found it, or where an import by name looks."""
    known = py_module_attr_get(cstr("<extension files>"), module_name)
    if not ptr_is_null(known) or py_err_occurred() != 0:
        return known
    if not ptr_is_null(_linked_extension(module_name)):
        return py_str_new(_linked_path(), strlen(_linked_path()))
    path = _extension_path(module_name)
    if ptr_is_null(path):
        if py_err_occurred():
            return null()
        known = global_load_ptr("py_None")
        py_incref(known)
        return known
    known = py_str_new(path, strlen(path))
    free(path)
    return known


def _linked_path():
    """What stands for the file of an extension linked into the program."""
    return cstr("<statically linked>")


def _linked_extension(module_name):
    return _find_linked_extension_from(int_to_ptr(atomic_load_i64(
        global_addr("pcc_linked_extensions"), 0, "acquire"
    )), module_name)


def _native_extension_import_by_name_into(module_name, slots) -> None:
    if ptr_is_null(module_name) or load_i8(module_name, 0) == 0:
        return
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(module_name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred():
        return
    if _made_its_only_module(module_name) != 0:
        _runtime_error(cstr("native extension reinitialization unavailable after sys.modules deletion"), module_name)
        return
    if py_compiled_module_ensure_parent_packages(module_name) != 0:
        return
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(module_name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred():
        return
    if _made_its_only_module(module_name) != 0:
        _runtime_error(cstr("native extension reinitialization unavailable after prior initialization attempt"), module_name)
        return
    linked_init = _linked_extension(module_name)
    if not ptr_is_null(linked_init):
        _native_extension_import_into(module_name, _linked_path(), linked_init, slots)
        return
    path = _extension_path(module_name)
    if not ptr_is_null(path):
        store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_native_extension_load(module_name, path))
        free(path)


@c_abi_export("py_native_extension_import_by_name")
def py_native_extension_import_by_name(module_name):
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_extension_module_frame_map"), slots)
    _native_extension_import_by_name_into(module_name, slots)
    return py_sys_modules_owner_finish(slots)
