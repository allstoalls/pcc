"""Conservative new owner for nonescaping automatic fundamental volatile scalars.

The old C compiler does not yet retain general lvalue qualifier provenance.
Only an entire unambiguous source unit whose volatile declarations are direct,
fundamental automatic locals is admitted here. Existing mixed or address-taking
routes must not be silently routed through this partial owner.
"""
from pcc.frontends.c.ast import c_ast


_FUNDAMENTAL_WORDS = frozenset(("char", "short", "int", "signed", "unsigned", "long", "_Bool", "float", "double"))


def _has_volatile(node):
    pending = [node]
    while pending:
        item = pending.pop()
        if "volatile" in (getattr(item, "quals", None) or ()):
            return True
        if isinstance(item, c_ast.ArrayDecl) and "volatile" in (item.dim_quals or ()):
            return True
        pending.extend(child for _, child in item.children())
    return False


def _direct_volatile_scalar(decl):
    if (not isinstance(decl, c_ast.Decl) or not decl.name
            or not isinstance(decl.type, c_ast.TypeDecl)
            or not isinstance(decl.type.type, c_ast.IdentifierType)
            or "volatile" not in (decl.quals or ())
            or (decl.storage and any(word in decl.storage for word in ("static", "extern", "typedef", "_Thread_local")))):
        return False
    names = decl.type.type.names
    # Do not infer typedefs, extended wide values, or long-double storage from
    # spelling. Ordinary supported fundamental widths only.
    return bool(names) and all(word in _FUNDAMENTAL_WORDS for word in names) and not (
        "long" in names and "double" in names)


def admit_direct_volatile_unit(ast):
    if not isinstance(ast, c_ast.FileAST):
        return ()
    accepted = []
    actual = False
    for ext in ast.ext or ():
        if not isinstance(ext, c_ast.FuncDef):
            if _has_volatile(ext):
                return ()
            continue
        if _has_volatile(ext.decl) or any(_has_volatile(node) for node in (ext.param_decls or ())):
            return ()
        declarations = []
        all_names = {}
        read_names = set()
        address_names = set()
        contains_asm = False
        pending = [ext.body]
        while pending:
            node = pending.pop()
            if isinstance(node, c_ast.Decl):
                if node.name:
                    all_names[node.name] = all_names.get(node.name, 0) + 1
                if _has_volatile(node.type) or "volatile" in (node.quals or ()):
                    if not _direct_volatile_scalar(node):
                        return ()
                    declarations.append(node)
                    # The admitted TypeDecl's qualifier is already accounted
                    # for; inspect its initializer for escaped/mixed uses.
                    if node.init is not None:
                        pending.append(node.init)
                    continue
            if isinstance(node, c_ast.ID):
                read_names.add(node.name)
            elif isinstance(node, c_ast.UnaryOp) and node.op == "&":
                # A GNU wrapper, conditional or projected lvalue may also
                # expose the binding; do not assume direct syntax alone.
                inner = [node.expr]
                while inner:
                    operand = inner.pop()
                    if isinstance(operand, c_ast.ID):
                        address_names.add(operand.name)
                    inner.extend(child for _, child in operand.children())
            elif isinstance(node, c_ast.AsmStatement):
                contains_asm = True
            elif isinstance(node, (c_ast.PtrDecl, c_ast.TypeDecl, c_ast.Typename, c_ast.Typedef)) and "volatile" in (getattr(node, "quals", None) or ()):
                return ()
            pending.extend(child for _, child in node.children())
        if not declarations:
            continue
        if contains_asm:
            return ()
        for decl in declarations:
            # A duplicate lexical spelling or any actual address-taking is
            # not proof of a single direct binding. Preserve the old route.
            if all_names[decl.name] != 1 or decl.name in address_names:
                return ()
            actual = actual or decl.init is not None or decl.name in read_names
            accepted.append(decl)
    return tuple(accepted) if actual else ()
