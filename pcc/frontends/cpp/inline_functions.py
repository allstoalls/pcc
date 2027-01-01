"""Functions that each unit defines for itself ([dcl.inline], [basic.def.odr]/10).

They are the inline functions, the functions that a class defines in its body
([class.mfct]/1) and the implicit instantiations of templates. Every translation
unit that uses such a function defines it, as a weak definition. One that does
not use it emits nothing, so a header adds no reference to what its inline
functions call. The same holds for the static functions of a unit, for its
inline variables and for its virtual function tables, which only constructors
and destructors name, and the code that constructs or destroys an object of a
class with virtual bases. An explicit instantiation is always emitted
([temp.explicit]).
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.passes.global_dce import is_attribute_root
from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.virtual_functions import TABLE_OBJECT


def references(node, names):
    """The names in `names` that `node` mentions."""
    found, pending = set(), [node]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.ID) and node.name in names:
            found.add(node.name)
        pending.extend(child for _, child in node.children())
    return found


def _kept(parser):
    """The functions of the explicit instantiations."""
    return {instance.c_name for instance in parser.explicit_instantiations}


def _name(item):
    return item.decl.name if isinstance(item, c_ast.FuncDef) else item.name


def _discardable(item, kept):
    if isinstance(item, c_ast.Decl):
        return item.name is not None and item.name.startswith(TABLE_OBJECT)
    return (isinstance(item, c_ast.FuncDef) and item.decl.name not in kept
            and not is_attribute_root(item.decl)
            and (item.decl.definition_linkage == "external_odr" or "static" in (item.decl.storage or ())))


def drop_unused(parser, declarations, instances):
    """Both lists without the discardable definitions that nothing else reaches."""
    kept = _kept(parser)
    objects = {item.name: item for item in parser.inline_constant_objects}
    bodies, others = dict(objects), []
    for item in declarations + instances:
        if _discardable(item, kept):
            bodies[_name(item)] = item
        else:
            others.append(item)
    if not bodies:
        return declarations, instances
    from pcc.frontends.cpp.virtual_tables import array_definitions
    reached, used, tables = [], set(), []
    for item in others:
        reached.extend(references(item, bodies))
    while reached:
        name = reached.pop()
        if name not in used:
            used.add(name)
            added = [bodies[name]]
            if name in parser.virtual_table_arrays:
                added = array_definitions(parser, parser.virtual_table_arrays[name])
                tables.extend(added)
            for item in added:
                reached.extend(references(item, bodies))

    def needed(items):
        return [item for item in items if not _discardable(item, kept) or _name(item) in used]
    parser.inline_constant_objects = [item for name, item in objects.items() if name in used]
    return needed(declarations) + tables, needed(instances)


def _entered_by_jump(statement):
    pending = [statement]
    while pending:
        node = pending.pop()
        if isinstance(node, (c_ast.Label, c_ast.Case, c_ast.Default)):
            return True
        pending.extend(child for _, child in node.children())
    return False


def if_statement(fact, condition, consequent, alternative, coord):
    """An if statement without the branch that a constant condition never takes.

    The branch was checked and its templates were instantiated. It is not
    executed, so what only it calls needs no definition in the program.
    """
    if fact.status == KNOWN:
        if fact.value:
            if alternative is not None and not _entered_by_jump(alternative):
                alternative = None
        elif not _entered_by_jump(consequent):
            consequent = c_ast.EmptyStatement(coord)
    return c_ast.If(condition, consequent, alternative, coord)
