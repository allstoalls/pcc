# The names of sys that few programs use: what switches a tool off works, as in CPython.
import sys


def attempt(function, *args, **keywords):
    try:
        print(function.__name__, function(*args, **keywords))
    except Exception as error:
        print(function.__name__, type(error).__name__, error)


monitoring = sys.monitoring
print(monitoring, monitoring.events, monitoring.DEBUGGER_ID, monitoring.COVERAGE_ID, monitoring.OPTIMIZER_ID)
attempt(monitoring.use_tool_id, 9, "x")
attempt(monitoring.use_tool_id, 1, "x")
attempt(monitoring.use_tool_id, 1, "y")
attempt(monitoring.use_tool_id, 2, 3)
attempt(monitoring.use_tool_id, "x", "y")
attempt(monitoring.get_tool, 1)
attempt(monitoring.get_events, 1)
attempt(monitoring.set_events, 1, 0)
attempt(monitoring.set_events, 1, 1 << 20)
attempt(monitoring.set_events, 1, -1)
attempt(monitoring.set_events, 2, 0)
attempt(monitoring.register_callback, 1, 1, print)
attempt(monitoring.register_callback, 1, 1, None)
attempt(monitoring.register_callback, 1, 3, None)
attempt(monitoring.register_callback, 1, 1 << 20, None)
attempt(monitoring.get_local_events, 1, 3)
attempt(monitoring.restart_events)
attempt(monitoring.free_tool_id, 1)
attempt(monitoring.get_tool, 1)
print(sys.abi_info, sys.get_asyncgen_hooks(), sys.get_asyncgen_hooks().firstiter, sys.set_asyncgen_hooks(None, None))
attempt(sys.set_asyncgen_hooks, 3)
attempt(sys.set_asyncgen_hooks, finalizer=3)
attempt(sys.set_coroutine_origin_tracking_depth, -1)
attempt(sys.set_coroutine_origin_tracking_depth, 0)
print(sys.get_coroutine_origin_tracking_depth(), sys.get_lazy_imports(), sys.get_lazy_imports_filter())
attempt(sys.set_lazy_imports, "x")
attempt(sys.set_lazy_imports, 3)
attempt(sys.set_lazy_imports, "normal")
attempt(sys.set_lazy_imports_filter, 3)
attempt(sys.set_lazy_imports_filter, None)
attempt(sys.call_tracing, max, (1, 5))
attempt(sys.call_tracing, len, [1])
attempt(sys.activate_stack_trampoline, 3)
attempt(sys.activate_stack_trampoline, "x")
print(sys.deactivate_stack_trampoline(), sys.is_stack_trampoline_active(), sys._is_gil_enabled())
print(sys.call_tracing.__module__, sys.get_lazy_imports.__doc__.split("\n")[0], hasattr(sys, "no_such_name"))
try:
    sys.no_such_name
except AttributeError as error:
    print(error)

from sys import get_lazy_imports as lazy_mode, monitoring as tool_events

print(lazy_mode(), tool_events is sys.monitoring)
try:
    from sys import no_such_name
except ImportError as error:
    print(error)
