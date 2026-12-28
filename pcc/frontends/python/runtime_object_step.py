"""The object step of an owned runtime build: optimized IR to object bytes.

``build_runtime_archive`` compiles every runtime module to optimized IR
first, then emits every object, because an object depends on two facts of
the other modules: which declared globals the archive defines, and which of
their small functions a module calls. Everything the second step does is in
this module, and nothing else is: its import closure is the compiler
identity of an object (``runtime_step_records``). A frontend edit that
leaves a module's IR unchanged therefore leaves its object valid.
"""

import json
import os
import sys

from pcc.backend.self_backend_target_match import is_x86_64_linux_triple, is_x86_64_windows_triple


# The Makefile compiles these modules with automatic safepoint polls off
# (PCC_IMPLICIT_THREAD_SAFEPOINTS=0) and the kernel without the runtime pass
# list; the owned builder mirrors both settings.
_THREAD_KERNEL_MODULE = "freestanding_thread_kernel_pthread"
_NO_IMPLICIT_POLL_MODULES = (
    _THREAD_KERNEL_MODULE, "freestanding_process_main", "freestanding_darwin_main",
    "py_runtime_log", "py_file_open", "py_os_mkdir",
    "py_cleanup_runtime", "py_exc_traceback",
    "py_capi_method_entry", "py_list_native_entry",
    "freestanding_gc_pressure",
    # A new process runs these between fork and exec, where a poll could wait
    # for a collector that only the parent has.
    "freestanding_posix_process", "freestanding_darwin_posix", "freestanding_linux_posix",
    # A signal handler and a thread unknown to the runtime run these.
    "freestanding_fault_report", "freestanding_posix_faults",
    # The allocator calls this one under any lock.
    "freestanding_memory_trace",
)


def cross_module_inline_target(target: str) -> bool:
    """Targets whose archive imports small definitions across modules
    (runtime_cross_module_inline). The owned linkers of arm64 Darwin and of
    x86-64 Linux have been executed with a thread-local variable that another
    object defines; the other targets keep each module's own definitions."""
    return target.startswith(("arm64-apple-darwin", "aarch64-apple-darwin")) or is_x86_64_linux_triple(target)


def keeps_importable_definitions(target: str) -> bool:
    """Whether a module's own inlining leaves the definitions that others copy
    small (``inline-defined-keep``), and no others are copied. Copies of up to
    64 instructions made the x86-64 archive 2.5 times as large."""
    return is_x86_64_linux_triple(target)


OUTLINE_PASS = "outline-slow-paths"
#: The same in the object phase, where small definitions have been copied already.
OUTLINE_LAST_PASS = "outline-slow-paths-last"
# Virtual threads run on threads of their own, so what this module does is
# never done by the only thread.
SEVERAL_THREADS = "py_virtual_thread_runtime"


def _without_pass(passes: str, pass_name: str) -> str:
    return ",".join(name.strip() for name in passes.split(",")
                    if name.strip() and name.strip() != pass_name)


def imports_cross_module_definitions(name: str, source_text: str) -> bool:
    """Freestanding modules allow no helper beyond their exports, the kernel
    keeps its uninlined paths and modules without implicit polls must not
    gain a copy's polls."""
    if name in _NO_IMPLICIT_POLL_MODULES:
        return False
    return "\n__pcc_freestanding__ = True" not in source_text


def defers_outlining(imports_definitions: bool, target: str, passes: str) -> bool:
    """Whether a two-phase build outlines a module's slow paths in its object
    phase instead of its IR phase.

    The object phase inlines cross-module definitions into an importing
    module. Outlining before that would let the inliner copy a fast path,
    with the tail calls into its slow functions, into a caller, where those
    calls are ordinary calls that need the caller's frame. So the outlining
    of an importing module runs after the import, whether or not anything
    is imported.
    """
    return (OUTLINE_PASS in [part.strip() for part in passes.split(",")]
            and cross_module_inline_target(target)
            and imports_definitions)


_NOT_IMAGE_DEFINITIONS = ("external", "extern_weak", "internal", "private", "available_externally")


def _global_line_prefix(line: str) -> tuple[str, list[str], str]:
    """(``@name``, linkage/attribute words before global/constant, rest)."""
    head, sep, rest = line.partition(" = ")
    if not sep:
        return "", [], ""
    prefix: list[str] = []
    found = False
    for word in rest.split():
        if word == "global" or word == "constant":
            found = True
            break
        prefix.append(word)
    if not found:
        return "", [], ""
    return head, prefix, rest


def runtime_image_local_globals(ir_texts: list[str]) -> frozenset[str]:
    """``@name`` of every data global a runtime module defines publicly.

    The runtime archive is linked whole into one image, so a declaration of
    such a name in another runtime module resolves inside that image.
    Thread-local globals keep their TLV path and are not listed.
    """
    names: set[str] = set()
    for text in ir_texts:
        for line in text.splitlines():
            if not line.startswith("@"):
                continue
            head, prefix, _rest = _global_line_prefix(line)
            if not head:
                continue
            local = True
            for word in prefix:
                if word in _NOT_IMAGE_DEFINITIONS or word.startswith("thread_local"):
                    local = False
            if local:
                names.add(head)
    return frozenset(names)


def mark_image_local_declarations(ir_text: str, image_local: frozenset[str]) -> str:
    """Mark ``external`` declarations of image-local globals ``dso_local``.

    LLVM's "resolved within this linkage unit": the backend then addresses
    them with adrp + PAGEOFF instead of a GOT load. Other declarations (the
    platform's ``environ``) are unchanged.
    """
    lines = ir_text.split("\n")
    changed = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("@"):
            head, prefix, rest = _global_line_prefix(line)
            if (head in image_local and prefix and prefix[0] == "external"
                    and "dso_local" not in prefix and rest.startswith("external ")):
                thread_local = False
                for word in prefix:
                    if word.startswith("thread_local"):
                        thread_local = True
                if not thread_local:
                    lines[index] = head + " = external dso_local " + rest[len("external "):]
                    changed = True
        index += 1
    if not changed:
        return ir_text
    return "\n".join(lines)


def declared_image_local_globals(ir_text: str, imported: list, image_local: frozenset[str]) -> set[str]:
    """The image-local names ``mark_image_local_declarations`` can find.

    ``imported`` holds ``[name, entry]`` of the cross-module definitions the
    module receives; their declarations join the module's own. The other
    names of ``image_local`` cannot change this module's object.
    """
    heads: set[str] = set()
    for line in ir_text.split("\n"):
        if line.startswith("@"):
            heads.add(line.partition(" = ")[0])
    for _name, entry in imported:
        for declaration in entry["declarations"].values():
            if declaration.startswith("@"):
                heads.add(declaration.partition(" = ")[0])
    return heads & image_local


def read_image_local_globals(path: str) -> frozenset[str]:
    with open(path, encoding="utf-8") as stream:
        return frozenset(line.strip() for line in stream.read().split("\n") if line.strip())


def read_ir(path: str) -> str:
    """IR text as the frontend made it: files are in host text mode."""
    with open(path, "rb") as stream:
        return stream.read().decode("utf-8").replace("\r\n", "\n")


_MODULE_INITIALIZER = "@_pcc_py_module_top_"


def without_module_initializer(ir_text: str) -> str:
    """``ir_text`` without the function that runs the module's top level.

    A program's entry calls the initializer of each module it imports. A
    member of the runtime archive is compiled alone and no program imports
    it, so nothing calls its ``_pcc_py_module_top_<module>``: the constants
    its functions read are static initializers
    (tests/python/test_runtime_substrate_spike.py checks that on the
    optimized IR, which keeps the function). Left in, it takes a copy of
    every imported definition at each of its calls and is emitted into the
    archive and every program. A module that refers to its initializer
    keeps it.
    """
    at = ir_text.find(_MODULE_INITIALIZER)
    if at < 0 or ir_text.find(_MODULE_INITIALIZER, at + 1) >= 0:
        return ir_text
    start = ir_text.rfind("\n", 0, at) + 1
    if not ir_text.startswith("define ", start):
        return ir_text
    end = ir_text.find("\n}\n", at)
    if end < 0:
        return ir_text
    return ir_text[:start] + ir_text[end + 3:]


def link_time_ir(ir_text: str, name: str, imports_definitions: bool, deferred: bool,
                 inline_table: dict | None) -> str:
    """``ir_text`` without its initializer, after the cross-module import, the
    outlining it defers and the last step for thread-local addresses."""
    from pcc.ir.optimization.lone_tls_address import lone_tls_address_text

    ir_text = _imported_ir(ir_text, name, imports_definitions, deferred, inline_table)
    if name != SEVERAL_THREADS:
        ir_text, _changed = lone_tls_address_text(ir_text)
    return ir_text


def _imported_ir(ir_text: str, name: str, imports_definitions: bool, deferred: bool,
                 inline_table: dict | None) -> str:
    from pcc.ir.optimization.driver import optimize_ir

    ir_text = without_module_initializer(ir_text)
    if inline_table and imports_definitions:
        from pcc.frontends.python.runtime_cross_module_inline import (
            IMPORT_PASSES,
            import_cross_module_definitions,
        )
        imported, copies = import_cross_module_definitions(ir_text, inline_table, name)
        if copies:
            return optimize_ir(imported, IMPORT_PASSES if deferred else _without_pass(IMPORT_PASSES, OUTLINE_LAST_PASS))
    if deferred:
        return optimize_ir(ir_text, OUTLINE_LAST_PASS + ",share-tls-address,dce")
    return ir_text


def typed_mir_runtime_target(target: str) -> bool:
    """Targets whose runtime objects come from the graph-colouring x86-64
    route. It is a property of the target, so receipts and cache paths carry
    no key for it."""
    return is_x86_64_linux_triple(target) or is_x86_64_windows_triple(target)


def emit_runtime_object(ir_text: str, target: str, name: str) -> bytes:
    """Only runtime emission supplies an x86 module identity to the backend."""
    from pcc.backend.owned_object_emit import emit_owned_object

    if typed_mir_runtime_target(target):
        return emit_owned_object(ir_text, target, x86_runtime_module=name)
    return emit_owned_object(ir_text, target)


def host_load_guard(manifest: dict):
    """The check of what a host worker loads; None for a native compiler.

    ``import sys`` directly before the comparison keeps the host-only module
    out of native dependency discovery.
    """
    import sys as execution_runtime
    if execution_runtime.implementation.name != "pcc":
        from pcc.frontends.python.runtime_build_guard import guard_from_manifest

        return guard_from_manifest(manifest)
    return None


def run_object_worker(manifest: dict, guard=None) -> int:
    """Emit the objects a worker manifest names from their optimized IR.

    ``<name>.opt.ll`` is the input. ``<name>.ll`` is the IR the object is
    emitted from, which the receipt hashes.
    """
    target = manifest["target"]
    output_dir = manifest["output_dir"]
    image_local = read_image_local_globals(manifest["image_local_path"])
    inline_table = None
    if manifest.get("inline_table_path"):
        with open(manifest["inline_table_path"], encoding="utf-8") as stream:
            inline_table = json.loads(stream.read())
    for name in manifest["names"]:
        facts = manifest["modules"][name]
        base = os.path.join(output_dir, name)
        ir_text = link_time_ir(read_ir(base + ".opt.ll"), name, facts["imports_definitions"],
                               facts["defers_outlining"], inline_table)
        ir_text = mark_image_local_declarations(ir_text, image_local)
        data = emit_runtime_object(ir_text, target, name)
        with open(base + ".ll", "w", encoding="utf-8") as stream:
            stream.write(ir_text)
        with open(base + ".o", "wb") as stream:
            stream.write(data)
        if guard is not None:
            guard.check(name)
    return 0


def main(argv: list[str]) -> int:
    """Host worker entry: ``python -m`` this module with one manifest."""
    with open(argv[0], encoding="utf-8") as stream:
        manifest = json.loads(stream.read())
    return run_object_worker(manifest, host_load_guard(manifest))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
