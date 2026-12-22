"""Definitions of `noexcept` functions, N4659 [except.spec]/11-12.

An exception that leaves such a function calls std::terminate. pcc has no
unwinding, so a definition is accepted only when nothing can leave it: every
call in its body is to a function that is declared not to throw, or to one
whose body in this unit has the same property. A call through a pointer and a
call of any other undefined function are not proven.

Bodies of functions defined later and of template specializations are known at
the end of the unit. finish() checks the obligations there. Functions that
call each other are proven together: a cycle of calls throws nothing itself.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic

# [res.on.exception.handling]/2: these C library functions do not throw.
LIBRARY = frozenset(("memcpy", "memmove", "memset", "memcmp", "strlen", "abort"))


def oblige(parser, symbol, coord):
    """The definition of `symbol` that is being bound must not throw."""
    parser.nonthrowing_definitions.add(symbol.c_name)
    parser.nonthrowing_obligations.append((symbol.c_name, coord))


def finish(parser, declarations):
    """Prove every obligation whose definition the unit emits."""
    if not parser.nonthrowing_obligations:
        return
    definitions = {}
    for item in declarations:
        if isinstance(item, c_ast.FuncDef):
            definitions[item.decl.name] = item
    proven = set()
    for name, coord in parser.nonthrowing_obligations:
        if name not in definitions:
            continue  # Nothing uses this inline function, so it is not emitted.
        culprit = _escape(parser, definitions, name, proven)
        if culprit is not None:
            raise CppDiagnostic("cpp.unsupported.exceptions",
                                "a noexcept function requires calls that are proven not to throw, "
                                "and " + culprit + " is not", coord)


def _escape(parser, definitions, name, proven):
    """The first call reachable from `name` that is not proven, or None."""
    visited, functions = {name}, [name]
    while functions:
        function = definitions[functions.pop()]
        locals_, calls = set(), []
        pending = [function]
        while pending:
            node = pending.pop()
            if isinstance(node, c_ast.Decl) and node is not function.decl and node.name is not None:
                locals_.add(node.name)
            elif isinstance(node, c_ast.FuncCall) and node not in parser.nonthrowing_calls:
                calls.append(node)
            pending.extend([child for _name, child in node.children()])
        for call in calls:
            callee = call.name.name if isinstance(call.name, c_ast.ID) else None
            if callee is None or callee in locals_:
                return "a call through a pointer"
            if callee in parser.nonthrowing_definitions or callee in proven or callee in visited:
                continue
            if callee not in definitions:
                if callee in LIBRARY:
                    continue
                return "'" + callee + "'"
            visited.add(callee)
            functions.append(callee)
    proven.update(visited)
    return None
