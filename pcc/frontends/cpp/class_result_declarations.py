"""Class-result source signatures and completed-class physical declarations.

Pending declarations are deliberately NOT C AST nodes. Every projection consumes
one canonical function's separately classified ABI, never a changed source dtype.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import being_completed, is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified


def admitted_signature(parser, dtype, member_definition, template_parameters, coord):
    if template_parameters or parser.parsing_template:
        return False
    plain = unqualified(dtype)
    if not is_class_type(plain):
        return False
    # The only incomplete result we defer is the actual enclosing class. Other
    # forward declarations keep the old unsupported result diagnostic.
    from pcc.frontends.cpp.pending_signatures import awaited_argument
    if (not plain.complete and getattr(plain, 'complete_layout', None) is not None
            and plain.selected_pattern().members is not None and not being_completed(plain)
            and (member_definition is None or plain is not member_definition.dtype)
            and awaited_argument(plain, declared=parser._peek().value != "{") is None):
        plain.complete_layout(coord)
    if not plain.complete:
        return member_definition is not None and plain is member_definition.dtype
    from pcc.frontends.cpp.class_result_abi import classify_result
    return classify_result(parser, dtype, coord) == 'indirect'


def plan_for(parser, symbol, coord):
    from pcc.frontends.cpp.class_result_abi import IndirectResult
    plan = getattr(symbol, 'class_result_abi', None)
    if plan is None:
        plan = IndirectResult(parser, symbol, coord)
        symbol.class_result_abi = plan
    if plan.result_type is not unqualified(symbol.dtype) or plan.linkage_name != symbol.c_name:
        raise CppDiagnostic('cpp.class-result-identity', 'class result ABI/source identity changed', coord)
    return plan


def plan_specialization(parser, selected, coord):
    """The specialization of a retained template and a deduced result have a result class of their own.

    A function of a class whose default values are being bound has no C declaration yet.
    """
    from pcc.frontends.cpp.class_result_abi import classify_result
    origin = getattr(selected, 'template_origin', None)
    plain = unqualified(selected.dtype)
    if not is_class_type(plain) or selected.deduced_result is None and not selected.awaited_result and (
            origin is None or not bound_from_tokens(origin, selected.template_arguments)):
        return
    if not plain.complete and getattr(plain, 'complete_layout', None) is not None:
        plain.complete_layout(coord)
    if plain.complete and classify_result(parser, plain, coord) == 'indirect':
        plan_for(parser, selected, coord)


def bound_from_tokens(origin, arguments):
    """Whether the tokens of the template form this specialization, so that its return statements know the result object."""
    if getattr(origin, 'bind_signature_type', None) is not None:
        return True
    from pcc.frontends.cpp.member_templates import beyond_patterns
    return getattr(origin, 'ordinary_member_template', False) and any(map(beyond_patterns, arguments))


def specialized_declaration(parser, instance, parameters, coord):
    """The C declaration of a specialization. `parameters` starts with `this` if it has one."""
    if instance.variadic:
        parameters = [*parameters, c_ast.EllipsisParam(coord)]
    plan = getattr(instance, 'class_result_abi', None)
    if plan is None:
        declaration = parser._decl(instance.c_name, instance.dtype, coord)
        declaration.type = c_ast.FuncDecl(c_ast.ParamList(parameters, coord), declaration.type, coord)
        return declaration
    instance.class_result_hidden_name = parser._fresh_projection_name('__pcc_cpp_result_dest_')
    return plan.declaration(parser, parameters, instance.class_result_hidden_name, coord)


class DeferredClassResultDeclaration:
    def __init__(self, symbol, parameters, coord):
        self.symbol, self.parameters, self.coord = symbol, parameters, coord
        symbol.awaited_result = True

    def materialize(self, parser):
        symbol = self.symbol
        symbol.awaited_result = False
        from pcc.frontends.cpp.class_values import trivially_copied
        from pcc.frontends.cpp.class_result_abi import classify_result
        if trivially_copied(symbol.dtype) or classify_result(parser, symbol.dtype, self.coord) == 'c-aggregate':
            return self.ordinary(parser)
        plan = plan_for(parser, symbol, self.coord)
        hidden = getattr(symbol, 'class_result_hidden_name', None)
        if hidden is None:
            hidden = parser._fresh_projection_name('__pcc_cpp_result_dest_')
            symbol.class_result_hidden_name = hidden
        declaration = plan.declaration(parser, self.parameters, hidden, self.coord)
        if symbol.noreturn:
            declaration.funcspec = ['_Noreturn']
        if symbol.internal_linkage:
            declaration.storage = ['static']
        return declaration


    def ordinary(self, parser):
        """The completed class is returned as a C aggregate: no hidden object."""
        declaration = parser._decl(self.symbol.c_name, self.symbol.dtype, self.coord)
        if self.symbol.noreturn:
            declaration.funcspec = ['_Noreturn']
        declaration.type = c_ast.FuncDecl(c_ast.ParamList(self.parameters, self.coord),
                                          declaration.type, self.coord)
        if self.symbol.internal_linkage:
            declaration.storage = ['static']
        return declaration


def materialize_completed_class(parser, definition):
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.class_parameters import indirect
    from pcc.frontends.cpp.empty_values import left_out, split_parameters
    for coord, function, declarations, parameters in definition.own_value_parameters:
        if trivially_copied(definition.dtype):
            break
        if not indirect(parser, definition.dtype, coord) and not left_out(parser, definition.dtype, coord):
            raise CppDiagnostic('cpp.unsupported.class-value-abi',
                                'class by-value function ABI/lifetime is not implemented', coord)
        for declaration, symbol, dtype in parameters:
            passed, objects = split_parameters(parser, [declaration], [symbol], [dtype])
            position = [item is declaration for item in declarations].index(True)
            declarations[position:position + 1] = passed
            function.parameter_objects = [*function.parameter_objects, *objects]
    replacements = {}
    for index, item in enumerate(definition.method_declarations):
        if isinstance(item, DeferredClassResultDeclaration):
            concrete = item.materialize(parser)
            replacements[id(item)] = concrete
            definition.method_declarations[index] = concrete
    for pending in definition.inline_methods:
        if isinstance(pending.declaration, DeferredClassResultDeclaration):
            pending.declaration = replacements[id(pending.declaration)]
