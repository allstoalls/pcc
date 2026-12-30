"""The runtime archive in a Darwin link of C objects without a Python program.

Apart from ``darwin_c_library``, which every Darwin link loads: choosing an
archive can build one, and that reaches the whole Python frontend.
"""

from .darwin_c_library import DARWIN_C_LIBRARY


def c_runtime_path(objects, target, archives=()):
    """Select the verified archive for a C link with no PCC Python host.

    A member that the link takes from an input archive can add C references.
    The archive linker chooses the members later, in input order, so every
    member counts here. An archive without one needs no runtime, which a
    host of another platform may not have.
    """
    from .macho_archive import read_member_data
    from .macho_exec import _external_symbol_state

    _, imports = _external_symbol_state(objects)
    for path in archives:
        with open(path, "rb") as stream:
            members = read_member_data(stream.read())
        for member in members:
            _, undefined = _external_symbol_state([member.data])
            imports.update(undefined)
    if not any(name in imports for name in DARWIN_C_LIBRARY):
        return None
    from pcc.frontends.python.pipeline import _ensure_runtime
    return _ensure_runtime(False, target_triple=target)


def standalone_library_inputs(objects, target, exports):
    """Keep the C runtime private to a standalone shared library."""
    from .macho_exec import _external_symbol_state, prepare_executable_object

    path = c_runtime_path(objects, target)
    if path is None:
        return objects, exports
    defined, _ = _external_symbol_state(objects)
    with open(path, "rb") as stream:
        archive = stream.read()
    merged = prepare_executable_object(objects, archives=[archive], _relinked=True)
    return [merged], exports or tuple(sorted(defined))
