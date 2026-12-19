"""C++ inputs for the owned shared library linker."""


def darwin_shared_inputs(objects, target, *, export_symbols=()):
    """Supply default C++ allocation functions privately to a Mach-O library.

    The executable driver uses the same weak definitions. Preserve the
    original public surface (including strong replacements), or the explicit
    export list of an extension. The library publisher still rejects any
    weak definition that would need cross-image coalescing.
    """
    from pcc.backend.macho_exec import _external_symbol_state
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import cxx_allocation_support_unit

    defined, required = _external_symbol_state(objects)
    if not required:
        return objects, export_symbols
    _, ir, _, definitions = cxx_allocation_support_unit(target)
    if not any("_" + name in required for _, name, _ in definitions):
        return objects, export_symbols
    return [*objects, emit_owned_object(ir, target)], export_symbols or tuple(sorted(defined))
