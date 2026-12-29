"""Link a functional program with the production counted-object runtime.

All five frontends emit void run(i32). The program reads its own arguments
from the platform. Its exit primitive terminates the process directly.
"""
from pcc.driver.cli_program_link import is_program_target, link_with_runtime, runtime_archive as _runtime


# Emit the entry in the same object as the program. Normal return releases
# the program's globals and pools inside run. Drain the remaining cycles
# without applying the thresholds or reporting policy of a test harness.
_MAIN = """
declare void @py_gc_init()
declare i64 @py_gc_collect()

define i32 @main(i32 %argc, ptr %argv, ptr %envp) {
entry:
  call void @py_gc_init()
  call void @run(i32 0)
  br label %collect
collect:
  %freed = call i64 @py_gc_collect()
  %again = icmp sgt i64 %freed, 0
  br i1 %again, label %collect, label %done
done:
  ret i32 0
}
"""


def link_functional_program(module, target) -> bytes:
    """Return one executable for a functional module or its PCC IR text."""
    from pcc.backend.owned_object_emit import emit_owned_object

    if not is_program_target(target):
        raise ValueError("no owned functional program link for " + target)
    program = emit_owned_object(str(module) + _MAIN, target)
    return link_with_runtime([program], _runtime(target), target)
