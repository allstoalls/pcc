"""Link a functional program with the production counted-object runtime.

All five frontends emit void run(i32). The program reads its own arguments
from the platform. Its exit primitive terminates the process directly.
"""
import os

from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple, is_wasm64_triple, is_x86_64_linux_triple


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


def _runtime(target):
    from pcc.driver.paths import resolve_pcc_dir_from_environment
    from pcc.frontends.python.owned_runtime_build import ensure_target_runtime
    from pcc.frontends.python.pipeline import _runtime_archive_wheel_stamp_matches
    from pcc.frontends.python.pipeline_runtime_archive import runtime_build_mode
    from pcc.frontends.python.pipeline_targets import host_target_triple

    if runtime_build_mode() != "owned":
        raise ValueError("functional programs require the owned runtime")
    directory = os.path.join(resolve_pcc_dir_from_environment(__file__), "runtime")
    return ensure_target_runtime(
        directory, target, packaged_archive=os.path.join(directory, "libpy_runtime_pcc_py.a"),
        wheel_matches=_runtime_archive_wheel_stamp_matches if target == host_target_triple() else None,
    )


def _linux_image(program, archive, target):
    import tempfile
    from pcc.backend.owned_elf_link import link_inputs

    # The runtime supplies _start, including environment and TLS setup.
    with tempfile.TemporaryDirectory(prefix="pcc-functional-") as directory:
        source = os.path.join(directory, "program.o")
        output = os.path.join(directory, "program")
        with open(source, "wb") as stream:
            stream.write(program)
        link_inputs(target=target, output=output, objects=[source], archives=[archive], entry="_start")
        with open(output, "rb") as stream:
            return stream.read()


def link_functional_program(module, target) -> bytes:
    """Return one executable for a functional module or its PCC IR text."""
    from pcc.backend.owned_object_emit import emit_owned_object

    darwin = is_aarch64_darwin_triple(target)
    if not darwin and not is_x86_64_linux_triple(target) and not is_wasm64_triple(target):
        raise ValueError("no owned functional program link for " + target)
    program = emit_owned_object(str(module) + _MAIN, target)
    archive = _runtime(target)
    if is_wasm64_triple(target):
        from pcc.backend.wasm64_program import link_wasm64_program

        return link_wasm64_program([("program", program)], archive)
    if darwin:
        from pcc.backend.macho_exec import link_executable

        with open(archive, "rb") as stream:
            runtime = stream.read()
        return link_executable([program], archives=[runtime], entry="_main")
    return _linux_image(program, archive, target)
