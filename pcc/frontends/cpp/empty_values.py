"""Values of empty classes: `T{}`, results, and parameters passed by value.

N4659 [expr.type.conv], [expr.call]/4, [over.best.ics]/6. A trivial copy of an
empty class copies nothing. Its arguments occupy no register and no stack in
the arm64 Darwin and x86-64 System V calling conventions, so the C function has
no parameter for them. On AArch64 Linux they are bytes without a value, and the C
function has a `char` for each. A named parameter is an object of the function body.
Windows also passes a byte.

The C object of such a class is one byte of padding. A base class subobject can
share that byte with a member, so no value of an empty class is ever stored
into an existing object. It can initialize a complete object of a block.

The result of a function is that byte. Both conventions above, and those of
AArch64 Linux, give the caller no result for such a class. The register that
the C function sets is one that every call can change, and no caller uses it.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, ReferenceType, unqualified


def _only_trivial_default(definition):
    """Whether the declared constructors of an empty class are at most a public `[explicit] T() = default;`."""
    return all(getattr(constructor, "constructor_defaulted", False) and not constructor.parameters
               and constructor.access == "public"
               for constructor in definition.constructors.overloads)


def _default_only(owner):
    """Whether only a trivial default constructor makes objects of this empty class."""
    from pcc.frontends.cpp.inheritance import base_chain
    return all(_only_trivial_default(step.definition) for step in [owner, *base_chain(owner)])


def empty_value(dtype):
    """A complete empty class whose copies and destruction are trivial."""
    from pcc.frontends.cpp.class_values import passed_by_value
    from pcc.frontends.cpp.classes import ClassType
    from pcc.frontends.cpp.inheritance import base_chain
    owner = unqualified(dtype)
    if not isinstance(owner, ClassType) or not owner.complete or owner.is_union:
        return False
    if any([step.definition.members or step.definition.dynamic for step in [owner, *base_chain(owner)]]):
        return False
    return passed_by_value(owner.definition)


def assigns_nothing(dtype):
    """Whether the copy assignment of this class is trivial and there is nothing to copy.

    Its constructors and its destructor have no part in that.
    """
    from pcc.frontends.cpp.class_values import assigned_trivially
    from pcc.frontends.cpp.inheritance import base_chain
    owner = unqualified(dtype)
    return owner.complete and not owner.is_union and all(
        [not step.definition.members and not step.definition.dynamic and assigned_trivially(step)
         for step in [owner, *base_chain(owner)]])


def takes_byte(dtype):
    """Whether the C function has a parameter without a value for this empty class."""
    return unqualified(dtype).definition.empty_byte


def omitted(dtype, coord):
    """The C arguments for an empty class, whose value is not passed."""
    return [c_ast.Constant("int", "0", coord)] if takes_byte(dtype) else []


def left_out(parser, dtype, coord):
    """Whether the C function gets no value for a parameter of this type."""
    from pcc.frontends.cpp.classes import ClassType, complete_if_defined
    owner = unqualified(dtype)
    if not isinstance(owner, ClassType):
        return False
    complete_if_defined(owner, coord)
    return empty_value(owner)


def returned(parser, dtype, retained=False):
    """Whether a function here, or a specialization of a retained template, can return this empty class."""
    from pcc.frontends.cpp.references import ordinary_class_result_context
    return (retained or ordinary_class_result_context(parser)) and empty_value(dtype)


def initializer(parser, expression, dtype):
    """The C value that copy-initializes a returned or declared empty object, or None."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.references import ordinary_class_result_context
    if (not is_class_type(expression.dtype) or unqualified(expression.dtype) is not unqualified(dtype)
            or not ordinary_class_result_context(parser) or not empty_value(dtype)):
        return None
    return expression.node


def element_conversion(parser):
    """How a clause becomes the C value of an array element or a member of an aggregate."""
    def convert(expression, dtype, coord):
        from pcc.frontends.cpp.class_result_guards import reject_pending
        from pcc.frontends.cpp.classes import is_class_type
        if isinstance(dtype, ReferenceType) and is_class_type(dtype.referent):
            from pcc.frontends.cpp.reference_members import element
            return element(parser, expression, dtype, coord)
        node = None if isinstance(dtype, ReferenceType) else initializer(parser, expression, dtype)
        if node is None:
            return parser._convert(expression, dtype, coord)
        reject_pending("conversion", coord, expression)
        return node
    return convert


def split_parameters(parser, declarations, symbols, dtypes):
    """The C parameters, and the objects that named empty parameters denote."""
    from pcc.frontends.cpp.class_parameters import declaration as address_declaration, indirect
    passed, objects = [], []
    for declaration, symbol, dtype in zip(declarations, symbols, dtypes):
        if indirect(parser, dtype, declaration.coord):
            passed.append(address_declaration(parser, declaration, symbol, dtype))
        elif not left_out(parser, dtype, declaration.coord):
            passed.append(declaration)
        else:
            if takes_byte(dtype):
                passed.append(parser._decl(parser._fresh_projection_name("__pcc_cpp_empty_"), "char", declaration.coord))
            if symbol is None:
                continue
            objects.append(parser._decl(symbol.c_name, dtype, declaration.coord,
                                        c_ast.InitList([c_ast.Constant("int", "0", declaration.coord)],
                                                       declaration.coord)))
    return passed, objects


def passed_parameters(parser, parameters, coord):
    """The positions of the parameters that the C function has."""
    return tuple(index for index, dtype in enumerate(parameters)
                 if not left_out(parser, dtype, coord) or takes_byte(dtype))


def leave_out(parser, arguments, parameters, coord):
    """Statements that evaluate left-out arguments, and the arguments with None for each of those."""
    evaluations, result = [], []
    for argument, target in zip(arguments, parameters):
        if not accepts(parser, argument, target, coord):
            result.append(argument)
            continue
        evaluated = evaluation(argument, coord)
        if evaluated is not None:
            evaluations.append(evaluated)
        result.append(None)
    return evaluations, result


def accepts(parser, argument, target, coord):
    """Whether `argument` initializes a left-out parameter of type `target`."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.inheritance import derived_to_base, require_accessible_base
    from pcc.frontends.cpp.references import ordinary_class_result_context
    if (isinstance(target, ReferenceType) or not is_class_type(argument.dtype) or not is_class_type(target)
            or not ordinary_class_result_context(parser) or not left_out(parser, target, coord)):
        return False
    if unqualified(argument.dtype) is unqualified(target):
        from pcc.frontends.cpp.implicit_members import copying_constructors
        _require_copy(parser, argument, unqualified(target), coord)
        return (not any(constructor.template_parameters
                        for constructor in unqualified(target).definition.constructors.overloads)
                or copying_constructors(parser, target, argument, coord) is None)
    if not derived_to_base(argument.dtype, target):
        return False
    require_accessible_base(parser.scope, unqualified(argument.dtype), unqualified(target), coord)
    _require_copy(parser, argument, unqualified(target), coord)
    return True


def _require_copy(parser, argument, owner, coord):
    """Check the copy or move of this empty class from an object, although it does nothing."""
    from pcc.frontends.cpp.class_result_objects import require_copy
    from pcc.frontends.cpp.implicit_members import copies_memory
    from pcc.frontends.cpp.parser import Expression
    same = unqualified(argument.dtype) is owner
    if (copies_memory(owner.definition, False) or owner.definition.constructors.overloads and any(
            [constructor.template_parameters for constructor in owner.definition.constructors.overloads])
            or same and not argument.lvalue and argument.xvalue_object is None and not argument.assignment_result):
        return  # [dcl.init]/17.6.1: a prvalue of the class is the object itself.
    source = Expression(c_ast.Constant("int", "0", coord),
                        ConstType(owner) if isinstance(argument.dtype, ConstType) else owner,
                        argument.lvalue or argument.assignment_result)
    if not source.lvalue:  # An xvalue, or the base subobject of a prvalue, which is one as well.
        source.xvalue_object = Expression(source.node, source.dtype, True)
    require_copy(parser, source, coord)


def assign(parser, lhs, rhs, coord):
    """`lhs = rhs` where the class of `lhs` is empty, or None. Only the operands are evaluated."""
    from pcc.frontends.cpp.assignment_results import lvalue
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.constants import not_constant
    from pcc.frontends.cpp.inheritance import derived_to_base, require_accessible_base
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import ordinary_class_result_context
    from pcc.frontends.cpp.types import ConstType
    if (not is_class_type(lhs.dtype) or not is_class_type(rhs.dtype) or not ordinary_class_result_context(parser)
            or not assigns_nothing(lhs.dtype)):
        return None
    if unqualified(rhs.dtype) is not unqualified(lhs.dtype):
        if not derived_to_base(rhs.dtype, lhs.dtype):
            return None
        require_accessible_base(parser.scope, unqualified(rhs.dtype), unqualified(lhs.dtype), coord)
    lhs = lvalue(parser, lhs, coord)
    if not lhs.lvalue:
        raise CppDiagnostic("cpp.unsupported.class-temporaries",
                            "assignment to a class temporary is not implemented", coord)
    if isinstance(lhs.dtype, ConstType):
        raise CppDiagnostic("cpp.const-assignment", "assignment requires a modifiable lvalue", coord)
    node = lhs.node
    effects = None
    if not isinstance(node, c_ast.ID) or evaluation(rhs, coord) is not None:
        # [expr.ass]/1 sequences the right operand first.
        address = node.expr if isinstance(node, c_ast.UnaryOp) and node.op == "*" else c_ast.UnaryOp("&", node, coord)
        evaluated = evaluation(rhs, coord)
        effects = c_ast.StmtExpr(c_ast.Compound(
            [address] if evaluated is None else [evaluated, address], coord), coord)
        node = c_ast.UnaryOp("*", effects, coord)
    return Expression(node, lhs.dtype, True, discarded_known=True, discarded_node=effects,
                      constant_fact=not_constant(unqualified(lhs.dtype), "modification of a runtime object", coord))


def evaluation(argument, coord):
    """The statement that evaluates an argument whose value is not passed."""
    if isinstance(argument.node, c_ast.ID):
        return None
    if not argument.lvalue or argument.assignment_result:
        return argument.node
    node = argument.node
    return node.expr if isinstance(node, c_ast.UnaryOp) and node.op == "*" else c_ast.UnaryOp("&", node, coord)


def temporary(parser, dtype, coord):
    """`T{}` or `T()`; the opening bracket is ahead. None for another class."""
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(dtype)
    if not ordinary_class_result_context(parser) or not empty_value(owner):
        return None
    if parser._peek().value == "{":
        from pcc.frontends.cpp.initializers import parse_initializer_list
        return listed(parser, owner, parse_initializer_list(parser), coord)
    from pcc.frontends.cpp.class_values import from_arguments, parse_call_arguments
    from pcc.frontends.cpp.constructors import parse_constructor_argument
    arguments = parse_call_arguments(parser, parse_constructor_argument)
    if arguments or not _default_only(owner):
        return from_arguments(parser, owner, arguments, coord)
    return empty_object(parser, owner, coord)


def listed(parser, dtype, clauses, coord, *, copy_initialization=False):
    """The value of a braced list that initializes an empty class, or None for another class."""
    from pcc.frontends.cpp.initializers import ListInitializer
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(dtype)
    if not ordinary_class_result_context(parser) or not empty_value(owner):
        return None
    from pcc.frontends.cpp.designated_initializers import ordered
    clauses = ordered(clauses, owner)
    if clauses.clauses:
        only = clauses.clauses[0]
        if len(clauses.clauses) == 1 and not isinstance(only, ListInitializer) and unqualified(only.dtype) is owner:
            return only
    if len(clauses.clauses) == 1 and not isinstance(clauses.clauses[0], ListInitializer):  # [dcl.init.list]/3.1
        made = copied(parser, clauses.clauses[0], owner, coord)
        if made is not None:
            return made
    if not _default_only(owner) or clauses.clauses and owner.definition.aggregate and owner.definition.bases:
        from pcc.frontends.cpp.class_values import constructed_from_list
        return constructed_from_list(parser, owner, clauses, coord, copy_initialization=copy_initialization)
    if clauses.clauses:
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "a temporary of an empty class is implemented only with an empty initializer", coord)
    if copy_initialization and any(constructor.constructor_explicit
                                   for constructor in owner.definition.constructors.overloads):
        # [over.match.list]
        raise CppDiagnostic("cpp.explicit-copy-list", "copy-list-initialization selected an explicit constructor", coord)
    return empty_object(parser, owner, coord)


def copied(parser, argument, owner, coord):
    """`owner(argument)` where an object of the class or of a derived class gives the value, or None."""
    from pcc.frontends.cpp.class_values import value
    if not accepts(parser, argument, owner, coord):
        return None
    if unqualified(argument.dtype) is owner and not argument.lvalue and argument.xvalue_object is None:
        return argument  # [dcl.init]/17.6.1
    name, evaluated = parser._fresh_projection_name("__pcc_cpp_temporary_"), evaluation(argument, coord)
    body = [parser._decl(name, owner, coord, c_ast.InitList([], coord)), c_ast.ID(name, coord)]
    return value(c_ast.StmtExpr(c_ast.Compound(
        body if evaluated is None else [evaluated, *body], coord), coord), owner, coord)


def empty_object(parser, owner, coord):
    """The value of an empty class, which one object of its own holds."""
    from pcc.frontends.cpp.class_values import value
    from pcc.frontends.cpp.classes import empty_list_initialize
    from pcc.frontends.cpp.initializers import ListInitializer
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    definition = owner.definition
    if definition.constructors.overloads and not definition.aggregate:
        # [dcl.init]/8: a trivial defaulted constructor, which `explicit` keeps from being an aggregate's.
        from pcc.frontends.cpp.default_constructors import require_usable
        selected, = definition.constructors.overloads
        parser.scope.check_member_access(selected, coord)
        require_usable(selected, coord, object_type=owner)
        initializer = c_ast.InitList([], coord)
    else:
        initializer = empty_list_initialize(owner, coord, scope=parser.scope)
    body = [parser._decl(name, owner, coord, initializer), c_ast.ID(name, coord)]
    result = value(c_ast.StmtExpr(c_ast.Compound(body, coord), coord), owner, coord)
    result.list_value = ListInitializer((), coord)
    return result
