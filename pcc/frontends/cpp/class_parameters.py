"""Parameters whose class is copied by a constructor or has a destructor.

N4659 [expr.call]/4, [class.temporary], Itanium C++ ABI 3.1.1. The caller
copy-initializes an object in the full-expression of the call, passes its
address and destroys it when that full-expression ends. The C function has a
pointer for the parameter, and the body names the object through it. The
signature, the mangled name and overload resolution keep the class.

Classes that are copied trivially are C aggregates (class_values), and empty
ones are absent from the C function (empty_values).
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.types import PointerType, ReferenceType, unqualified


def indirect(parser, dtype, coord):
    """Whether a parameter of this type is the address of an object."""
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(dtype)
    if not is_class_type(owner) or not ordinary_class_result_context(parser):
        return False
    complete_layout = getattr(owner, "complete_layout", None)
    if (complete_layout is not None and getattr(owner, "layout_state", None) == "incomplete"
            and owner.template_origin.dtype.members is not None):
        complete_layout(coord)
    if not owner.complete or trivially_copied(owner) or empty_value(owner):
        return False
    from pcc.frontends.cpp.class_result_abi import classify_result
    return classify_result(parser, owner, coord) == "indirect"


def declaration(parser, declared, symbol, dtype):
    """The C parameter for `declared`, which a function body names as `symbol`."""
    name = declared.name
    if name is not None:
        name = parser._fresh_projection_name("__pcc_cpp_parameter_")
        if symbol is not None:
            # `place` finds the uses by this name, which no field or inner object has.
            symbol.c_name, symbol.address_name = name + "_object", name
    return parser._decl(name, PointerType(unqualified(dtype)), declared.coord)


def place(symbols, body):
    """Name each such parameter in the body through its address."""
    from pcc.frontends.cpp.class_result_objects import place as place_object
    for symbol in symbols:
        if symbol is not None and symbol.address_name is not None:
            place_object(body, symbol, symbol.address_name)


def materialize(parser, argument, target, coord):
    """The object that the argument initializes and the statement that constructs it, or None."""
    if target is None or isinstance(target, ReferenceType) or not indirect(parser, target, coord):
        return None
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_result_prvalues import converted
    from pcc.frontends.cpp.class_temporaries import materialize as materialize_temporary
    owner = unqualified(target)
    if not pending_node(argument.node) or unqualified(argument.dtype) is not owner:
        source = None
        if pending_node(argument.node):
            from pcc.frontends.cpp.references import xvalue
            held, source = materialize_temporary(parser, argument, coord)
            argument = xvalue(held, coord)
        argument = converted(parser, owner, [parser._decay_array(argument)], coord, copy_initialization=True)
        held, construction = materialize_temporary(parser, argument, coord)
        if source is not None:
            construction = c_ast.Compound([source, construction], coord)
    else:
        held, construction = materialize_temporary(parser, argument, coord)
    held.parameter_object = True
    return held, construction


def passed(argument, coord):
    """The C argument of a materialized parameter, or None."""
    return c_ast.UnaryOp("&", argument.node, coord) if argument.parameter_object else None
