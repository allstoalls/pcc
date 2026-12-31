"""Typed C++ varargs over the existing owned C intrinsic owner.

N4659 [cstdarg.syn], [expr.call]; Itanium ellipsis z.
https://timsong-cpp.github.io/cppwp/n4659/cstdarg.syn
https://timsong-cpp.github.io/cppwp/n4659/expr.call#9
The private C AST va_arg shape is an explicit backend protocol, not source
rewriting or a declaration of an external C helper. Other ABI owners and
nontrivial argument/array lifetime semantics remain explicit capabilities.
"""
from pcc.frontends.c.ast import c_ast
from pcc.backend.self_backend_target_match import (
    is_aarch64_apple_triple, is_aarch64_linux_triple, is_wasm64_triple, is_x86_64_linux_triple,
    is_x86_64_windows_triple,
)
from pcc.frontends.cpp.bit_fields import promoted
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, contains_function,
    is_enum_type, pointer_type, unqualified,
)

BUILTINS = frozenset(('__builtin_va_start', '__builtin_va_arg',
                      '__builtin_va_end', '__builtin_va_copy'))


def supports_varargs(triple):
    # SysV x86_64 Linux's one-record array, AAPCS64 Linux's record, and the
    # char * cursor of Apple arm64, Windows and wasm64 (every variadic argument
    # is in memory, one after the other).
    return is_x86_64_linux_triple(triple) or is_aarch64_linux_triple(triple) or _char_cursor(triple)


def _char_cursor(triple):
    return is_aarch64_apple_triple(triple) or is_x86_64_windows_triple(triple) or is_wasm64_triple(triple)


def require_varargs_target(parser, coord):
    if not supports_varargs(parser.types.target_triple):
        raise CppDiagnostic('cpp.unsupported.varargs-target',
                            'owned C++ va_list execution requires Linux, arm64 Darwin, x86_64 Windows or wasm64', coord)


def convert_ellipsis_arguments(parser, arguments, coord):
    """One default-promotion owner for ordinary free and member ellipses.

    The call owner checks fixed formals. [expr.call]/9: a class with only trivial
    copies and a trivial destructor is passed as in C, and any class can be an
    argument that is not evaluated, as where `f(...)` is the last choice of a call.
    """
    from pcc.frontends.cpp.classes import is_class_type
    converted = []
    for argument in arguments:
        if is_class_type(argument.dtype):
            converted.append(_class_argument(parser, argument, coord))
            continue
        argument = promoted(parser, argument, coord)
        source = unqualified(argument.dtype)
        if is_enum_type(source) and source.scoped:
            raise CppDiagnostic("cpp.unsupported.variadic-argument",
                                "scoped-enum variadic argument ABI is not implemented", coord)
        if not parser.types.value_lowering_supported(source):
            raise CppDiagnostic("cpp.unsupported.variadic-argument",
                                "extended floating variadic argument ABI is not implemented", coord)
        destination = (PointerType("void") if source == "nullptr" else
                       "double" if source in ("float", "__fp16") else
                       parser.types.promote(source) if parser.types.integral_operand(source) else source)
        converted.append(parser._convert(argument, destination, coord))
    return converted


def _class_argument(parser, argument, coord):
    from pcc.frontends.cpp.class_values import same_class_value
    from pcc.frontends.cpp.classes import require_complete
    require_complete(argument.dtype, coord)
    if parser.unevaluated_depth:
        return argument.node
    value = same_class_value(parser, argument, unqualified(argument.dtype))
    if value is None:
        raise CppDiagnostic("cpp.unsupported.variadic-argument",
                            "an object of this class cannot be passed through an ellipsis", coord)
    return value


def _char_pointer_cursor(parser, expression, coord):
    # This va_list is char *: the header's typedef, which any char *
    # lvalue matches, as in the platform ABI. The C owner takes its address.
    dtype = expression.dtype
    if isinstance(dtype, ConstType):
        raise CppDiagnostic('cpp.unsupported.const-va-list', 'const va_list builtin access is not implemented', coord)
    if unqualified(dtype) != PointerType('char') or isinstance(unqualified(dtype).pointee, ConstType):
        raise CppDiagnostic('cpp.invalid-va-list', 'operand does not denote the owned va_list cursor', coord)
    if not getattr(expression, 'lvalue', False) or getattr(expression, 'assignment_result', False):
        raise CppDiagnostic('cpp.invalid-va-list', 'va_list cursor must be an lvalue', coord)
    parser._require_value(expression)
    return expression.node


_SYSV_RECORD = ('__pcc_sysv_va_list', (
    ('gp_offset', 'unsigned int'), ('fp_offset', 'unsigned int'),
    ('overflow_arg_area', PointerType('void')), ('reg_save_area', PointerType('void'))))
_AAPCS64_RECORD = ('__pcc_aapcs64_va_list', (
    ('__stack', PointerType('void')), ('__gr_top', PointerType('void')),
    ('__vr_top', PointerType('void')), ('__gr_offs', 'int'), ('__vr_offs', 'int')))


def _record_owner(parser, shape, coord):
    # The reserved implementation record defined by the owned ABI header, not
    # an arbitrary user's structurally similar record.
    name, expected = shape
    record = parser.scope.global_scope().names.get(name)
    if record is None or record.kind != 'type' or not getattr(record.dtype, 'complete', False):
        raise CppDiagnostic('cpp.invalid-va-list', 'a complete owned va_list ABI declaration is required', coord)
    owner = record.dtype
    fields = tuple((member.name, member.dtype) for member in owner.definition.members)
    if fields != expected or owner.definition.constructors.overloads or owner.definition.destructor is not None:
        raise CppDiagnostic('cpp.invalid-va-list-abi', 'owned va_list record does not match its target ABI', coord)
    return owner


def _aapcs64_cursor(parser, expression, coord):
    # The list is the record itself, a parameter included: a callee works on
    # its own copy, and the C owner takes the address of the lvalue.
    owner = _record_owner(parser, _AAPCS64_RECORD, coord)
    if unqualified(expression.dtype) is not owner:
        raise CppDiagnostic('cpp.invalid-va-list', 'operand does not denote the owned va_list cursor', coord)
    if isinstance(expression.dtype, ConstType):
        raise CppDiagnostic('cpp.unsupported.const-va-list', 'const va_list builtin access is not implemented', coord)
    if not getattr(expression, 'lvalue', False) or getattr(expression, 'assignment_result', False):
        raise CppDiagnostic('cpp.invalid-va-list', 'va_list cursor must be an lvalue', coord)
    parser._require_value(expression, allow_class=True)
    return expression.node


def _cursor(parser, expression, coord):
    if _char_cursor(parser.types.target_triple):
        return _char_pointer_cursor(parser, expression, coord)
    if is_aarch64_linux_triple(parser.types.target_triple):
        return _aapcs64_cursor(parser, expression, coord)
    owner = _record_owner(parser, _SYSV_RECORD, coord)
    dtype = unqualified(expression.dtype)
    if array_type(dtype):
        if dtype.bound != 1 or unqualified(dtype.element) is not owner:
            raise CppDiagnostic('cpp.invalid-va-list', 'va_list requires its exact one-record array type', coord)
        expression = parser._decay_array(expression)
        dtype = unqualified(expression.dtype)
    if not pointer_type(dtype) or unqualified(dtype.pointee) is not owner:
        raise CppDiagnostic('cpp.invalid-va-list', 'operand does not denote the owned va_list cursor', coord)
    if isinstance(dtype.pointee, ConstType):
        raise CppDiagnostic('cpp.unsupported.const-va-list', 'const va_list builtin access is not implemented', coord)
    parser._require_value(expression)
    # Both local record[1] and adjusted parameter record* reach C as record*.
    # Uniform &ap or void* erasure would break C's cursor/va_copy storage owner.
    return expression.node


def _last_parameter(parser, expression, coord):
    function = parser.current_function
    parameters = getattr(function, 'parameter_symbols', ())
    if function is None or not function.variadic or not parameters or parameters[-1] is None:
        raise CppDiagnostic('cpp.invalid-va-start', 'va_start requires a variadic definition with a named final parameter', coord)
    last = parameters[-1]
    if expression.symbol is not last or not expression.lvalue or expression.assignment_result:
        raise CppDiagnostic('cpp.invalid-va-start', 'va_start second operand must name the final fixed parameter', coord)
    # C++ [cstdarg.syn] uses the parameter's adjusted type, not the C-only
    # prohibition on array/function declaration spelling. An array parameter
    # adjusted to an object pointer retains that type under default promotions.
    plain = unqualified(last.dtype)
    if isinstance(plain, ReferenceType):
        raise CppDiagnostic('cpp.invalid-va-start', 'va_start final parameter cannot be a reference', coord)
    if (is_enum_type(plain) and not plain.scoped or plain in ('float', '__fp16', 'nullptr')
            or parser.types.integral(plain) and parser.types.promote(plain) != plain):
        raise CppDiagnostic('cpp.invalid-va-start', 'va_start final parameter must retain its default-promoted type', coord)


def parse_builtin(parser, token):
    from pcc.frontends.cpp.parser import Expression
    require_varargs_target(parser, token.coord)
    if parser.parsing_template or parser.instantiating_template:
        raise CppDiagnostic('cpp.unsupported.varargs-templates', 'dependent va_list builtin typing is not implemented', token.coord)
    parser._expect('(')
    first = parser._expression()
    cursor = _cursor(parser, first, token.coord)
    arguments = [cursor]
    dtype = 'void'
    if token.value == '__builtin_va_arg':
        parser._expect(',')
        dtype = unqualified(parser._abstract_pointer_type(parser._type()))
        if dtype in ('float', '__fp16'):
            raise CppDiagnostic('cpp.invalid-va-arg-type', 'va_arg ' + dtype + ' is changed by the default argument promotions', token.coord)
        if (contains_function(dtype) or is_enum_type(dtype)
                or not (parser.types.integral(dtype) or dtype == 'double' or pointer_type(dtype))):
            raise CppDiagnostic('cpp.unsupported.va-arg-type', 'va_arg requires an implemented promoted scalar or object pointer', token.coord)
        if parser.types.integral(dtype) and parser.types.promote(dtype) != dtype:
            raise CppDiagnostic('cpp.invalid-va-arg-type', 'va_arg type is changed by the default argument promotions', token.coord)
    elif token.value == '__builtin_va_start':
        parser._expect(',')
        last = parser._expression()
        _last_parameter(parser, last, token.coord)
        # The validated parmN identity affects the function ABI, not evaluation
        # of a fabricated extra operand to C's one-argument va_start intrinsic.
    elif token.value == '__builtin_va_copy':
        parser._expect(',')
        arguments.append(_cursor(parser, parser._expression(), token.coord))
    parser._expect(')')
    call = c_ast.FuncCall(c_ast.ID(token.value, token.coord), c_ast.ExprList(arguments, token.coord), token.coord)
    if token.value == '__builtin_va_arg':
        target = c_ast.Typename(None, [], parser._scalar_type(None, PointerType(dtype), token.coord), token.coord)
        # This exact typed dereference is consumed by existing C codegen's
        # va_arg owner. A generic untyped __builtin_va_arg call is not a value.
        call = c_ast.UnaryOp('*', c_ast.Cast(target, call, token.coord), token.coord)
        # Preserve the requested signedness at the C value boundary as well
        # as in C++ Sema, including an unsigned va_arg used without a store.
        value_type = c_ast.Typename(None, [], parser._scalar_type(None, dtype, token.coord), token.coord)
        call = c_ast.Cast(value_type, call, token.coord)
    return Expression(call, dtype)
