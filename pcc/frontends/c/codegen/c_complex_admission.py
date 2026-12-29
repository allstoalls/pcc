"""Decide whether a C translation unit's complex types are supported.

This runs on the parsed AST, before any pass may drop a declaration. A unit
that only declares file-scope complex typedefs and functions it never names,
as <complex.h> does, needs no complex lowering, so it keeps the ordinary pass
pipeline.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError

GAP = "C complex types are not implemented"
# Targets whose by-value float and double pairs are checked against the
# platform C compiler by tests/c/test_c_complex_values.py.
TARGETS = frozenset((
    "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin",
    "wasm64-unknown-unknown",
))


def _reject(node, reason):
    location = f"{node.coord}: " if getattr(node, "coord", None) else ""
    raise CodegenError(location + GAP + " " + reason)


def _names_complex(node, aliases):
    return (isinstance(node, c_ast.TypeDecl) and isinstance(node.type, c_ast.IdentifierType)
            and any(name == "_Complex" or name in aliases for name in node.type.names))


def _contains_complex(root, aliases):
    pending = [root]
    while pending:
        node = pending.pop()
        if _names_complex(node, aliases):
            return True
        pending.extend(child for _name, child in node.children())
    return False


def admit_complex_unit(ast, complex_types, target, constructor=None):
    """Return the functions with a complex signature, or None without a use.

    Raises CodegenError for a spelling, qualifier or target without a
    complete lowering.
    """
    from pcc.frontends.c.c_abi_layout import complex_real_type_names

    for node in complex_types:
        try:
            complex_real_type_names(node.names)
        except ValueError as exc:
            _reject(node, "for this spelling: " + str(exc))
    aliases = set()
    alias_types = set()
    for ext in ast.ext:
        if isinstance(ext, c_ast.Typedef) and _names_complex(ext.type, aliases):
            aliases.add(ext.name)
            alias_types.add(id(ext.type))
    functions = set()
    prototypes = set()
    referenced = set()
    used = constructor is not None
    present = used
    for ext in ast.ext:
        prototype = isinstance(ext, c_ast.Decl) and isinstance(ext.type, c_ast.FuncDecl)
        pending = [ext]
        while pending:
            node = pending.pop()
            if isinstance(node, c_ast.ID):
                referenced.add(node.name)
            if _names_complex(node, aliases):
                if "volatile" in (node.quals or ()):
                    _reject(node, "with a volatile qualifier")
                if id(node) not in alias_types:
                    present = True
                    if prototype:
                        prototypes.add(ext.name)
                    else:
                        used = True
            if (isinstance(node, c_ast.Decl) and isinstance(node.type, c_ast.FuncDecl)
                    and _contains_complex(node.type, aliases)):
                functions.add(node.name)
            pending.extend(child for _name, child in node.children())
    if not present:
        return None
    if target not in TARGETS:
        _reject(complex_types[0] if complex_types else constructor, "for target " + (target or "unknown"))
    return frozenset(functions) if used or prototypes & referenced else None
