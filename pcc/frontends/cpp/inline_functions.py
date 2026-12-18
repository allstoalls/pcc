"""External inline functions ([dcl.inline], [basic.def.odr]/10).

They are the `inline` functions at namespace scope and the member functions that
a library class (one in namespace std) without virtual functions defines in its
body ([class.mfct]/1). Every translation unit that uses such a function defines it, as a weak
definition. One that does not use it emits nothing, so a header with inline
functions adds no reference to the functions they call.
"""
from pcc.frontends.c.ast import c_ast


def references(node, names):
    """The names in `names` that `node` mentions."""
    found, pending = set(), [node]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.ID) and node.name in names:
            found.add(node.name)
        pending.extend(child for _, child in node.children())
    return found


def drop_unused(declarations, others, names):
    """`declarations` without the definitions in `names` that nothing else reaches."""
    if not names:
        return declarations
    bodies, reached = {}, []
    for item in declarations + others:
        if isinstance(item, c_ast.FuncDef) and item.decl.name in names:
            bodies[item.decl.name] = item
        else:
            reached.extend(references(item, names))
    used = set()
    while reached:
        name = reached.pop()
        if name not in used:
            used.add(name)
            if name in bodies:
                reached.extend(references(bodies[name], names))
    return [item for item in declarations
            if not (isinstance(item, c_ast.FuncDef) and item.decl.name in names and item.decl.name not in used)]
