"""Publish a shared library from prepared C units with the owned linkers."""

from __future__ import annotations

import os
import tempfile

from . import BackendUnavailable
from .self_backend_target_match import is_aarch64_linux_triple, is_x86_64_linux_triple


# A library's exit handlers belong to it: they run when it closes, or at the
# program's exit. The address of a private variable names the library.
_LIBRARY_ATEXIT = """
@library = internal global i8 0
declare i32 @__cxa_atexit(ptr, ptr, ptr)
declare void @__cxa_finalize(ptr)
define i32 @atexit(ptr %handler) {
entry:
  %status = call i32 @__cxa_atexit(ptr %handler, ptr null, ptr @library)
  ret i32 %status
}
define internal void @finalize() {
entry:
  call void @__cxa_finalize(ptr @library)
  ret void
}
@llvm.global_dtors = appending global [1 x { i32, ptr, ptr }] [{ i32, ptr, ptr } { i32 0, ptr @finalize, ptr null }]
"""


def shared_library_suffix(target: str) -> str:
    return ".so" if _is_linux(target) else ".dylib"


def _is_linux(target: str) -> bool:
    return is_aarch64_linux_triple(target) or is_x86_64_linux_triple(target)


def _darwin_image(units, target, output, link_args) -> bytes:
    from .darwin_c_runtime import standalone_library_inputs
    from .macho_shared import link_shared_library
    from .owned_object_emit import emit_owned_object
    from pcc.frontends.cpp.driver import is_cpp_path

    objects = [emit_owned_object(text, target) for _name, text, _return, _definitions in units]
    exports = ()
    if any(is_cpp_path(unit[0]) for unit in units):
        from pcc.frontends.cpp.shared import darwin_shared_inputs

        objects, exports = darwin_shared_inputs(objects, target)
    objects, exports = standalone_library_inputs(objects, target, exports)
    return link_shared_library(objects, target=target, identity=output,
                               link_args=link_args, export_symbols=exports)


def _library_atexit(target: str):
    from .elf_x86_64 import STV_HIDDEN, ElfObject, ElfSymbol
    from .owned_object_emit import assemble_position_independent

    obj = assemble_position_independent('target triple = "' + target + '"' + _LIBRARY_ATEXIT, target)
    symbols = []
    for symbol in obj.symbols:
        if symbol.name == "atexit":
            symbol = ElfSymbol(symbol.name, symbol.section_index, symbol.value, symbol.size,
                               symbol.binding, symbol.type, STV_HIDDEN)
        symbols.append(symbol)
    return ElfObject(obj.sections, tuple(symbols), obj.machine)


def _linux_image(units, target) -> bytes:
    from .elf_shared import link_shared_library
    from .elf_x86_64 import ElfError, _global_state
    from .linux_c_library import c_library_names
    from .owned_object_emit import assemble_position_independent

    objects = [assemble_position_independent(text, target) for _name, text, _return, _definitions in units]
    if "atexit" in _global_state(objects)[1]:
        objects.append(_library_atexit(target))
    try:
        return link_shared_library(objects, host_import_symbols=c_library_names(objects[0].machine))
    except ElfError as exc:
        raise BackendUnavailable(str(exc)) from exc


def validate_shared_request(target: str, units, link_args) -> None:
    """Refuse what the target's owned linker cannot build, before it starts."""
    if not _is_linux(target):
        from .macho_shared import validate_link_args, validate_target

        validate_target(target)
        validate_link_args(link_args)
        return
    from pcc.frontends.cpp.driver import is_cpp_path
    from .linux_c_library import C_LIBRARY_ARGUMENTS

    for argument in link_args:
        # The program that loads the library provides the C library.
        if argument not in C_LIBRARY_ARGUMENTS:
            raise BackendUnavailable("owned Linux linking does not support link argument " + repr(argument))
    if any(is_cpp_path(unit[0]) for unit in units):
        raise BackendUnavailable("owned Linux shared libraries do not support C++ yet")


def write_shared_library(units, output: str, *, target: str, link_args=()) -> None:
    """Link *units* and move the finished library to *output* in one step."""
    if _is_linux(target):
        data = _linux_image(units, target)
    else:
        data = _darwin_image(units, target, output, link_args)
    _publish(output, data)


def _module_exports(objects, module_name):
    """The functions the loader looks for: PyModExport_<name>, which gives the
    slots of the module, and PyInit_<name>."""
    from .macho_exec import _external_symbol_state

    names = ("_PyModExport_" + module_name, "_PyInit_" + module_name)
    defined = _external_symbol_state(objects)[0]
    return tuple(name for name in names if name in defined) or names[1:]


def write_shared_objects(objects, output: str, *, target: str, link_args, module_name: str, capi) -> None:
    """Link a library or an extension module from validated Mach-O inputs."""
    from .darwin_c_runtime import standalone_library_inputs
    from .macho_link import LinkError
    from .macho_shared import link_shared_library
    from pcc.frontends.cpp.shared import darwin_shared_inputs

    if bool(module_name) != bool(capi):
        raise BackendUnavailable("an extension requires a verified PCC C API inventory")
    try:
        exports = _module_exports(objects, module_name) if module_name else ()
        inputs, exports = darwin_shared_inputs(objects, target, export_symbols=exports)
        if not module_name:
            inputs, exports = standalone_library_inputs(inputs, target, exports)
        image = link_shared_library(
            inputs, target=target, identity=module_name or output,
            link_args=link_args, export_symbols=exports, host_import_symbols=capi,
        )
    except LinkError as exc:
        raise BackendUnavailable(str(exc)) from exc
    _publish(output, image)


def _publish(output: str, data: bytes) -> None:
    directory = os.path.dirname(os.path.abspath(output))
    descriptor, temporary = tempfile.mkstemp(dir=directory, prefix=".pcc-shared-")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, 0o755)
        os.replace(temporary, output)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
