"""pcc-Python owners of the C API of fork(), on systems that have it.

  PyOS_BeforeFork, PyOS_AfterFork_Parent, PyOS_AfterFork_Child, _Py_RestoreSignals

An extension or its library can call fork() at any time, so pcc_capi_fork_ready
gives the C library handlers that bring the runtime over a fork. They are
registered before the first extension is loaded. POSIX runs the oldest
handlers next to the fork itself: those of an extension run while the runtime
works as usual, also in the new process.

The three PyOS functions do what os.fork() does beside that: the callables of
os.register_at_fork(), and in the new process the state of signals, imports
and threads. A program with an extension that names one of them contains
``_posix_programs`` (_expand_native_extension_module_object_ports).
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import cstr, function_addr, global_addr, load_i32, load_i8, null, ptr_is_null, store_i32, target_sys_platform

py_decref = extern("py_decref", (c_ptr,), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_linked_module_import = extern("py_linked_module_import", (c_ptr,), c_ptr)
pcc_signal_set_disposition = extern("pcc_signal_set_disposition", (c_int64, c_int64), c_int64)
pcc_thread_fork_prepare = extern("pcc_thread_fork_prepare", (), c_void)
pcc_thread_fork_finish = extern("pcc_thread_fork_finish", (c_int64,), c_void)
pthread_atfork = extern("pthread_atfork", (c_ptr, c_ptr, c_ptr), c_int32)
Py_FatalError = extern("Py_FatalError", (c_ptr,), c_void)
PyErr_WriteUnraisable = extern("PyErr_WriteUnraisable", (c_ptr,), c_void)
PyGILState_Ensure = extern("PyGILState_Ensure", (), c_int32)
PyGILState_Release = extern("PyGILState_Release", (c_int32,), c_void)
PyObject_CallNoArgs = extern("PyObject_CallNoArgs", (c_ptr,), c_ptr)
PyObject_GetAttrString = extern("PyObject_GetAttrString", (c_ptr, c_ptr), c_ptr)


@c_abi_typed_export("pcc_capi_fork_prepare", "void", ())
def _fork_prepare() -> None:
    # The thread may be in Py_BEGIN_ALLOW_THREADS, or be one the runtime does
    # not know: it is a running one until the matching Release.
    PyGILState_Ensure()
    pcc_thread_fork_prepare()


@c_abi_typed_export("pcc_capi_fork_parent", "void", ())
def _fork_parent() -> None:
    pcc_thread_fork_finish(1)
    PyGILState_Release(0)


@c_abi_typed_export("pcc_capi_fork_child", "void", ())
def _fork_child() -> None:
    pcc_thread_fork_finish(0)
    PyGILState_Release(0)


@c_abi_export("pcc_capi_fork_ready")
def pcc_capi_fork_ready() -> None:
    handled = global_addr("pcc_posix_fork_handled")
    # iOS has no fork.
    if load_i32(handled, 0) != 0 or load_i8(target_sys_platform(), 0) == 105:
        return
    if pthread_atfork(function_addr("pcc_capi_fork_prepare"), function_addr("pcc_capi_fork_parent"),
                      function_addr("pcc_capi_fork_child")) == 0:
        store_i32(handled, 0, 1)


def _run(name) -> None:
    """Call a function of _posix_programs. These functions report no error."""
    module = py_linked_module_import(cstr("_posix_programs"))
    if ptr_is_null(module):
        if py_err_occurred() == 0:
            Py_FatalError(cstr("PyOS fork functions need _posix_programs, which this program does not contain"))
        PyErr_WriteUnraisable(null())
        return
    function = PyObject_GetAttrString(module, name)
    py_decref(module)
    result = null()
    if not ptr_is_null(function):
        result = PyObject_CallNoArgs(function)
        py_decref(function)
    if ptr_is_null(result):
        PyErr_WriteUnraisable(null())
        return
    py_decref(result)


@c_abi_typed_export("PyOS_BeforeFork", "void", ())
def PyOS_BeforeFork() -> None:
    _run(cstr("_before_fork_calls"))


@c_abi_typed_export("PyOS_AfterFork_Parent", "void", ())
def PyOS_AfterFork_Parent() -> None:
    _run(cstr("_after_fork_in_parent_calls"))


@c_abi_typed_export("PyOS_AfterFork_Child", "void", ())
def PyOS_AfterFork_Child() -> None:
    _run(cstr("_after_fork_in_child_calls"))


@c_abi_typed_export("_Py_RestoreSignals", "void", ())
def _Py_RestoreSignals() -> None:
    """The default action for the signals that a Python program ignores, before
    another program takes over the process."""
    pcc_signal_set_disposition(13, 0)  # SIGPIPE
    pcc_signal_set_disposition(25, 0)  # SIGXFSZ
