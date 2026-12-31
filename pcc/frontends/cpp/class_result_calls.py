"""Selected ordinary calls returning bounded nontrivial-for-calls classes.

A plan is a source class prvalue, never a disguised pointer expression. Calls
are emitted only when a destination owner consumes the plan. No overload or
access selection is performed here; the caller supplies the checked winner.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.class_result_abi import IndirectResult
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, const_qualified, unqualified


def _reject(coord, message):
    raise CppDiagnostic('cpp.unsupported.class-result-lifetime', message, coord)


from pcc.frontends.cpp.class_result_guards import PendingClassResult


class CallResultPlan(PendingClassResult):

    def __init__(self, parser, selected, converted_arguments, coord,
                 object_expression=None, discarded_object=None, temporaries=(), virtual=False):
        self.function = None
        self.abi = IndirectResult(parser, selected, coord)
        self.dtype = self.abi.result_type
        self.source_type = selected.dtype
        self.selected = selected
        self.preparation = []
        self.arguments = list(converted_arguments)
        parser.has_class_result_plans = True
        self.coord = coord
        self.owner = parser
        if parser.template_function is not None or parser.instantiating_template:
            _reject(coord, 'class result calls in template contexts are not owned')
        from pcc.frontends.cpp.empty_values import passed_parameters
        passed = len(passed_parameters(parser, selected.parameters, coord))
        if len(self.arguments) < passed or len(self.arguments) > passed and not selected.variadic:
            raise ValueError('selected result call requires expanded converted explicit arguments')
        nonstatic = (getattr(selected, 'class_owner', None) is not None
                     and not getattr(selected, 'method_static', False))
        if nonstatic:
            if object_expression is None or discarded_object is not None:
                raise ValueError('nonstatic result call requires one typed object address')
            from pcc.frontends.cpp.members import object_pointer_type
            this_type = object_pointer_type(selected)
            name = parser._fresh_projection_name('__pcc_cpp_result_this_')
            self.preparation.append(parser._decl(
                name, this_type, coord, parser._convert(object_expression, this_type, coord)))
            self.arguments.insert(0, c_ast.ID(name, coord))
            if virtual:
                from pcc.frontends.cpp.virtual_functions import callee
                self.function = callee(selected, c_ast.ID(name, coord), coord)
        elif object_expression is not None:
            raise ValueError('static/free call cannot consume implicit this')
        if discarded_object is not None:
            # x.static_f(args): object is still sequenced before arguments.
            self.preparation.append(discarded_object)
        # Storage of the arguments that `const T &` parameters are bound to.
        self.preparation.extend(temporaries)

    def emit_into(self, parser, destination, coord):
        """The call; like any other call it can have live automatic objects around it."""
        if parser is not self.owner:
            _reject(coord, 'a result plan cannot escape its semantic parser context')
        if unqualified(destination.dtype) != PointerType(self.dtype):
            raise CppDiagnostic('cpp.class-result-destination', 'result destination has wrong pointer type', coord)
        call = self.abi.call(destination.node, self.arguments, coord, self.function)
        return c_ast.Compound(self.preparation + [call], coord) if self.preparation else call


def selected_call(parser, selected, converted_arguments, coord,
                  object_expression=None, discarded_object=None, temporaries=(), virtual=False):
    """After selection/access/default expansion/conversion, before call_result.

    Receiver must be the original typed pointer expression, NOT separately
    evaluated or already packed into converted_arguments. Builder sequences it
    exactly once before the explicit arguments when materialized.
    """
    from pcc.frontends.cpp.constant_calls import exclude
    from pcc.frontends.cpp.parser import Expression
    exclude(parser, selected)
    plan = CallResultPlan(parser, selected, converted_arguments, coord,
                          object_expression, discarded_object, temporaries, virtual)
    result = Expression(plan, plan.source_type)
    result.constant_object = const_qualified(selected.dtype)
    return result
