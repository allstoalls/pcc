"""C++20: comparisons that `operator==` or `operator<=>` implements for another operator.

N4861 [over.match.oper]/3.4, 8 and 9, [over.match.best]/2.8 and 2.9. `x != y` can call
`x == y` or `y == x`, `x < y` can call `x <=> y` or `y <=> x`, and `==` and `<=>` can
exchange their operands. These functions compete with those of the written operator in one
overload resolution, which prefers them only if a conversion or the partial ordering of
templates decides so.

An `operator==` whose scope also declares the corresponding `operator!=` never exchanges
its operands. This is the later rule of [over.match.oper]/4, which keeps the meaning of
C++17 programs and which reference compilers apply to C++20.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol, ViableCandidates, best_viable, viable_candidates
from pcc.frontends.cpp.types import ReferenceType, RvalueReferenceType, unqualified

# The operator whose functions can implement each comparison.
OPERATIONS = {"==": "==", "!=": "==", "<=>": "<=>", "<": "<=>", ">": "<=>", "<=": "<=>", ">=": "<=>"}


def _group(operand, name):
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.inheritance import find_member
    owner = unqualified(operand.dtype)
    if not is_class_type(owner) or owner.definition is None:
        return None
    return find_member(owner, name)[0]


def _found(parser, operator, operands, coord):
    """The viable functions of this operator, or None if none is declared. A member has its object as first parameter."""
    from pcc.frontends.cpp import member_template_calls
    from pcc.frontends.cpp.array_references import argument_types
    from pcc.frontends.cpp.members import object_pointer_type
    from pcc.frontends.cpp.operators import _functions
    name = "operator" + operator
    group, functions = _group(operands[0], name), _functions(parser, name, operands, coord)
    if group is None and functions is None:
        return None
    combined, errors = Symbol(name, "function", coord), []
    if functions is not None:
        combined.overloads.extend(functions.overloads)
    if group is not None:
        # [over.match.funcs]/5: a member without a ref-qualifier takes a temporary object too.
        temporary = not (operands[0].lvalue or operands[0].assignment_result) or operands[0].rvalue_object
        members, errors = member_template_calls.candidates(parser, group, list(operands[1:]), coord, rvalue=temporary)
        for candidate in members.overloads:
            method = candidate.member_origin
            owner = object_pointer_type(method).pointee
            bound = RvalueReferenceType if not operands[0].lvalue and temporary and not getattr(method, "method_const", False) else ReferenceType
            receiver = bound(owner)
            candidate.parameters = (receiver,) + method.parameters
            candidate.member_group = group
            combined.overloads.append(candidate)
    found = viable_candidates(combined, argument_types(operands), parser.types, coord,
                              [operand.null_pointer for operand in operands],
                              [operand.lvalue or operand.assignment_result for operand in operands])
    found.errors.extend(errors)
    return found


def _declares_inequality(candidate):
    """[over.match.oper]/4: whether the scope of this operator== has the corresponding operator!=."""
    from pcc.frontends.cpp.templates import type_key
    method = getattr(candidate, "member_origin", None)
    function = method or candidate
    origin = function.template_origin or function
    scope = origin.owner if method is None else origin.class_owner.definition.scope
    group = None if scope is None else scope.names.get("operator!=")

    def signature(symbol):
        return (len(symbol.template_parameters), getattr(symbol, "method_const", False), symbol.method_ref_qualifier,
                tuple(map(type_key, symbol.parameters)))
    return group is not None and any(signature(other) == signature(origin) for other in group.overloads)


def _rewritten(candidate, exchanged):
    """A view of the candidate for the written operands, in their order."""
    view = Symbol(candidate.name, "function", candidate.coord, dtype=candidate.dtype,
                  parameters=tuple(reversed(candidate.parameters)) if exchanged else candidate.parameters)
    view.template_origin, view.template_arguments = candidate.template_origin, candidate.template_arguments
    view.deleted = getattr(candidate, "deleted", False)
    view.rewritten, view.function = 2 if exchanged else 1, candidate
    return view


def _candidates(parser, operator, operands, coord):
    """The functions of the written operator and the rewritten ones, for the operands in their written order."""
    from pcc.frontends.cpp.array_references import argument_types, separate
    operation = OPERATIONS[operator]
    declared, viable, errors, packed = False, [], [], []
    for name, exchanged in ((operator, False), (operation, False), (operation, True)):
        if name == operator and not exchanged and declared:
            continue  # == and <=> have no second set of candidates in the written order.
        found = _found(parser, name, operands[::-1] if exchanged else operands, coord)
        if found is None:
            continue
        declared = True
        errors.extend(found.errors)
        for candidate, ranks in found.viable:
            if name == operator and not exchanged:
                viable.append((candidate, ranks))
            elif not exchanged:
                viable.append((_rewritten(candidate, False), ranks))
            elif operation != "==" or not _declares_inequality(candidate):
                viable.append((_rewritten(candidate, True), ranks[::-1]))
            else:
                continue
            if candidate in found.packed:
                packed.append(viable[-1][0])
    if not declared:
        return None
    source_arguments, arrays = separate(argument_types(operands))
    return ViableCandidates([unqualified(argument) for argument in source_arguments], source_arguments, arrays,
                            [operand.null_pointer for operand in operands], viable, errors, packed)


def call(parser, operator, operands, coord):
    """The value of this comparison by an operator function, or None for the built-in operator."""
    from pcc.frontends.cpp.operators import builtin_operands, builtin_wins
    found = _candidates(parser, operator, operands, coord)
    if found is None:
        return None
    builtin = builtin_operands(parser, operator, operands)
    if builtin is not None and not found.viable and not found.errors:
        return None
    selected = best_viable("operator" + operator, found, parser.types, coord)
    rewritten = getattr(selected, "rewritten", 0)
    if builtin is not None and builtin_wins(parser, operator, operands, selected.parameters,
                                            bool(rewritten) or selected.template_origin is not None, builtin, coord):
        return None
    if not rewritten:
        return _call(parser, operator, operands, selected, coord)
    operation, exchanged = OPERATIONS[operator], rewritten == 2
    result = _call(parser, operation, operands[::-1] if exchanged else operands, selected.function, coord)
    if operation == "==":
        if unqualified(result.dtype) != "bool":
            raise CppDiagnostic("cpp.invalid-operands", "the operator== that implements '" + operator
                                + "' must return bool", coord)
        return result if operator == "==" else parser._unary_expression("!", result, coord)
    zero = parser._literal("int", "0", "int", coord, 0)
    return parser._binary_expression(operator, *((zero, result) if exchanged else (result, zero)), coord)


def _call(parser, operator, operands, selected, coord):
    from pcc.frontends.cpp import operators
    from pcc.frontends.cpp.members import single_overload
    method = getattr(selected, "member_origin", None)
    if method is None:
        alone = Symbol(selected.name, "function", coord)
        alone.overloads.append(selected.template_origin or selected)
        candidates = None, alone
    else:
        candidates = single_overload(selected.member_group, method.template_origin or method, coord), None
    return operators.call(parser, operator, operands, coord, candidates)
