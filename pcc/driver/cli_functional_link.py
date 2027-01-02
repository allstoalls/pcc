"""Link a functional program with the production counted-object runtime.

All five frontends emit void run(i32). The program reads its own arguments
from the platform. Its exit primitive terminates the process directly.
"""
import sys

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


_PART = 500_000  # At least how much intermediate code one process of the back end gets.


def _object(job):
    from pcc.backend.owned_object_emit import emit_owned_object

    return emit_owned_object(*job)


def program_objects(text, target) -> list:
    """The objects of a module. Several processes share the work for a large one."""
    from pcc.frontends.python.pipeline_ir_split import split_self_backend_ir_module_for_object_shards
    from pcc.frontends.python.pipeline_self_backend_config import jobs

    workers = jobs(max(1, len(text) // _PART))
    if workers == 1 or sys.implementation.name == "pcc" or target.startswith("wasm64"):
        return [_object((text, target))]
    import concurrent.futures
    import multiprocessing

    parts = split_self_backend_ir_module_for_object_shards(
        text, export_prefix="__pcc_part_", shard_bytes=max(_PART, len(text) // (2 * workers)))
    with concurrent.futures.ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork")) as pool:
        return list(pool.map(_object, [(part, target) for part in parts]))


def link_functional_program(module, target) -> bytes:
    """Return one executable for a functional module or its PCC IR text."""
    if not is_program_target(target):
        raise ValueError("no owned functional program link for " + target)
    return link_with_runtime(program_objects(str(module) + _MAIN, target), _runtime(target), target)
