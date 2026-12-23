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
    call_ptr0,
    calloc,
    cstr,
    define_global_ptr_null,
    define_global_i32,
    global_addr,
    memset,
    dynamic_library_close,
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
    store_i64,
    store_i8,
    store_ptr,
    strlen,
)


py_compiled_module_ensure_parent_packages = extern(
    "py_compiled_module_ensure_parent_packages", (c_ptr,), c_int32
)
py_sys_modules_import_cached = extern("py_sys_modules_import_cached", (c_ptr,), c_ptr)
py_sys_modules_publish = extern("py_sys_modules_publish", (c_ptr, c_ptr), c_int64)
py_sys_modules_finish_import = extern("py_sys_modules_finish_import", (c_ptr, c_ptr), c_ptr)
py_sys_modules_abort_import = extern("py_sys_modules_abort_import", (c_ptr, c_ptr), c_void)
py_sys_modules_rollback = extern("py_sys_modules_rollback", (c_ptr,), c_void)
py_sys_modules_owner_finish = extern("py_sys_modules_owner_finish", (c_ptr,), c_ptr)
pcc_gc_frame_enter = extern("pcc_gc_frame_enter", (c_ptr, c_ptr), c_void)
pcc_capi_module_from_def = extern("pcc_capi_module_from_def", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_capi_type_type_ready = extern("pcc_capi_type_type_ready", (), c_void)
pcc_capi_publish_exceptions = extern("pcc_capi_publish_exceptions", (), c_int32)
pcc_capi_module_run_exec_slots = extern(
    "pcc_capi_module_run_exec_slots", (c_ptr, c_ptr), c_int32
)
pcc_capi_state_attach_module = extern("pcc_capi_state_attach_module", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
pcc_platform_getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
pcc_platform_write = extern("pcc_platform_write", (c_int64, c_ptr, c_int64), c_int64)
dlerror = extern("dlerror", (), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
PyObject_GetAttrString = extern("PyObject_GetAttrString", (c_ptr, c_ptr), c_ptr)
PyObject_SetAttrString = extern("PyObject_SetAttrString", (c_ptr, c_ptr, c_ptr), c_int32)
PyUnicode_AsUTF8 = extern("PyUnicode_AsUTF8", (c_ptr,), c_ptr)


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


def _find_module(module_name):
    node = global_load_ptr("pcc_extension_modules")
    while ptr_is_null(node) == 0:
        if _cstr_equal(load_ptr(node, 0), module_name) != 0:
            return node
        node = load_ptr(node, 32)
    return null()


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


def _retain_extension_code(module_name, handle, path) -> int:
    # PyInit may publish methods, exception classes, or partial modules before
    # failing. Their machine code/data outlives cache removal. Retain the DSO
    # for process lifetime, independently of any strong module reference.
    # Node: name@0, handle@8, next@16, initialized@24 (0 until PyInit returns
    # a module or definition; see _code_owner_initialized), path@32 (NULL for
    # an extension linked into the program; see _import_beside_extensions).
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


def _code_owner_initialized(module_name) -> int:
    # Reinitialization is refused once PyInit has handed back a module or a
    # definition: pcc cannot rebuild a deleted module from it. A PyInit that
    # returned NULL initialized nothing, so the next import calls it again, as
    # CPython does. Concurrent attempts may publish two nodes for one name;
    # every match counts.
    owner = int_to_ptr(atomic_load_i64(
        global_addr("pcc_extension_code_owners"), 0, "acquire"
    ))
    while not ptr_is_null(owner):
        if _cstr_equal(load_ptr(owner, 0), module_name) != 0:
            if atomic_load_i64(owner, 24, "acquire") != 0:
                return 1
        owner = load_ptr(owner, 16)
    return 0


def _mark_code_owner_initialized(module_name) -> None:
    owner = int_to_ptr(atomic_load_i64(
        global_addr("pcc_extension_code_owners"), 0, "acquire"
    ))
    while not ptr_is_null(owner):
        if _cstr_equal(load_ptr(owner, 0), module_name) != 0:
            atomic_store_i64(owner, 24, 1, "release")
        owner = load_ptr(owner, 16)


def _leaf(module_name):
    leaf = module_name
    cursor = module_name
    while load_i8(cursor, 0) != 0:
        if load_i8(cursor, 0) == 46:
            leaf = ptr_add(cursor, 1)
        cursor = ptr_add(cursor, 1)
    return leaf


def _init_symbol(module_name):
    leaf = _leaf(module_name)
    leaf_len: int = strlen(leaf)
    symbol = malloc(leaf_len + 8)
    if ptr_is_null(symbol) != 0:
        return null()
    memcpy(symbol, cstr("PyInit_"), 7)
    memcpy(ptr_add(symbol, 7), leaf, leaf_len + 1)
    return symbol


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
    if _code_owner_initialized(module_name) != 0:
        _runtime_error(
            cstr("native extension reinitialization unavailable after sys.modules deletion"), module_name
        )
        return

    if py_compiled_module_ensure_parent_packages(module_name) != 0:
        return
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(module_name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
        return
    if _code_owner_initialized(module_name) != 0:
        _runtime_error(cstr("native extension reinitialization unavailable after prior initialization attempt"), module_name)
        return

    if pcc_capi_publish_exceptions() != 0:
        if py_err_occurred() == 0:
            _runtime_error(cstr("native extension import failed"), cstr("exception class initialization failed"))
        return
    handle = null()
    init = linked_init
    if ptr_is_null(init):
        # Constructors run inside dlopen, before module/type registries exist.
        # A managed executable's young-root proof ends before that first foreign
        # instruction, even if the import later fails or unloads its module.
        handle = dynamic_library_open_global(path)
        if ptr_is_null(handle) != 0:
            _runtime_error(cstr("dlopen failed"), dlerror())
            return

        symbol = _init_symbol(module_name)
        if ptr_is_null(symbol) != 0:
            dynamic_library_close(handle)
            _runtime_error(
                cstr("native extension import failed"), cstr("out of memory")
            )
            return
        dlerror()
        init = dynamic_library_symbol(handle, symbol)
        symbol_error = dlerror()
        if ptr_is_null(symbol_error) != 0 and ptr_is_null(init) == 0:
            free(symbol)
        else:
            if ptr_is_null(symbol_error) != 0:
                symbol_error = symbol
            # Materialize the diagnostic while both the fallback symbol and
            # loader-owned error text still have valid storage.
            _runtime_error(cstr("dlsym failed"), symbol_error)
            free(symbol)
            dynamic_library_close(handle)
            return

    # Keep the code-owner lifecycle identical for static and dynamic modules.
    # A static initializer has process lifetime and needs no library handle.
    origin = null()
    if ptr_is_null(linked_init):
        origin = path
    if ptr_is_null(_find_code_owner(module_name)) and _retain_extension_code(module_name, handle, origin) != 0:
        if not ptr_is_null(handle):
            dynamic_library_close(handle)
        _runtime_error(cstr("native extension import failed"), cstr("code ownership allocation failed"))
        return
    # An extension may read type's own slots straight from &PyType_Type.
    pcc_capi_type_type_ready()
    module = call_ptr0(init)
    if ptr_is_null(module) != 0:
        if py_err_occurred() == 0:
            _runtime_error(cstr("native extension init failed"), module_name)
            return
        return
    _mark_code_owner_initialized(module_name)

    # The PyInit result is a union of managed module and raw PyModuleDef.
    # Classify by the ABI marker with inline loads before any polling call;
    # raw definitions must never enter a managed root or lease.
    definition = null()
    if ptr_eq(load_ptr(module, 0), global_addr("pcc_capi_moduledef_marker")):
        definition = module
        store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, pcc_capi_module_from_def(definition, module_name, origin))
    else:
        store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, module)
    if ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE)) or py_err_occurred():
        if py_err_occurred() == 0:
            _runtime_error(cstr("native extension exec failed"), module_name)
            return
        return
    _set_import_attributes(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), module_name, origin)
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


def _set_import_attributes(module, module_name, origin) -> None:
    """importlib's _init_module_attrs: an extension module's __file__ is its
    spec's origin, the shared library it was loaded from, and __package__ the
    package its name lies in, unless the module already set one. It runs
    after creation (after PyInit, for single-phase init) and before the exec
    slots, as module_from_spec does."""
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
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_extension_module_frame_map"), slots)
    _native_extension_import_into(module_name, path, null(), slots)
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


def _try_candidate(module_name, site, site_len: int, relative, extension, slots) -> None:
    path = _candidate_path(site, site_len, relative, extension)
    if ptr_is_null(path):
        return
    if access(path, 0) == 0:
        store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_native_extension_import(module_name, path))
    free(path)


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


def _import_beside_extensions(module_name, relative, slots) -> None:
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
                _try_candidate(module_name, path, site_len, relative, ptr_add(path, site_len + strlen(name)), slots)
                if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred():
                    return
        owner = load_ptr(owner, 16)


def _native_extension_import_by_name_into(module_name, slots) -> None:
    if ptr_is_null(module_name) or load_i8(module_name, 0) == 0:
        return
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(module_name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred():
        return
    if _code_owner_initialized(module_name) != 0:
        _runtime_error(cstr("native extension reinitialization unavailable after sys.modules deletion"), module_name)
        return
    if py_compiled_module_ensure_parent_packages(module_name) != 0:
        return
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(module_name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred():
        return
    if _code_owner_initialized(module_name) != 0:
        _runtime_error(cstr("native extension reinitialization unavailable after prior initialization attempt"), module_name)
        return
    linked_init = _find_linked_extension_from(int_to_ptr(atomic_load_i64(
        global_addr("pcc_linked_extensions"), 0, "acquire"
    )), module_name)
    if not ptr_is_null(linked_init):
        _native_extension_import_into(module_name, cstr("<statically linked>"), linked_init, slots)
        return
    relative = _module_relpath(module_name)
    if ptr_is_null(relative):
        return
    start = pcc_platform_getenv(cstr("PCC_PACKAGE_SITE"))
    if ptr_is_null(start):
        start = cstr("")
    while load_i8(start, 0) != 0:
        end = start
        while load_i8(end, 0) != 0 and load_i8(end, 0) != 58:
            end = ptr_add(end, 1)
        site_len: int = 0
        cursor = start
        while not ptr_eq(cursor, end):
            site_len = site_len + 1
            cursor = ptr_add(cursor, 1)
        if site_len > 0:
            _try_candidate(module_name, start, site_len, relative, cstr(".so"), slots)
            if ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) and not py_err_occurred():
                _try_candidate(module_name, start, site_len, relative, cstr(".dylib"), slots)
            if ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) and not py_err_occurred():
                _try_candidate(module_name, start, site_len, relative, cstr(".pyd"), slots)
            if ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) and not py_err_occurred():
                _try_candidate(module_name, start, site_len, relative, cstr(".dll"), slots)
            if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred():
                free(relative)
                return
        if load_i8(end, 0) == 0:
            start = end
        else:
            start = ptr_add(end, 1)
    _import_beside_extensions(module_name, relative, slots)
    free(relative)


@c_abi_export("py_native_extension_import_by_name")
def py_native_extension_import_by_name(module_name):
    slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
    memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
    pcc_gc_frame_enter(global_addr("pcc_extension_module_frame_map"), slots)
    _native_extension_import_by_name_into(module_name, slots)
    return py_sys_modules_owner_finish(slots)
