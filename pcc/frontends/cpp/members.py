"""Member functions with nominal ownership and explicit static/object rules.

N4659 [class.mfct], [over.match.funcs], [class.access], [expr.call]; Itanium
ABI 3.1.2.1 and 5.1.5. For non-static members, the implicit this argument is
a real first parameter, not part of the source parameter list or its mangled
encoding. Static members have no object parameter ([class.static.mfct]). No object
header, second layout engine or private runtime is added. An unqualified call
of a virtual member loads its callee through virtual_functions.py.

The first emission boundary is non-inline declarations and out-of-class
bodies. In-class bodies require C++ inline/ODR emission, not C's TU-local
inline behavior, and therefore remain an explicit capability boundary.
"""

from pcc.frontends.cpp.array_references import argument_types
from pcc.frontends.cpp.class_result_guards import reject_pending
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol, resolve_overload
from pcc.frontends.cpp.templates import same_type
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, Substitutions, _mangle_type, encoded_operator, local_entity, unqualified,
)


def encoded_member_name(name, parameters=()):
    operator = encoded_operator(name, len(parameters) + 1)
    if operator is not None:
        return operator
    return str(len(name)) + name


def encoded_qualifiers(method):
    """The cv-qualifiers and the ref-qualifier in the nested name of a member function."""
    return ("K" if method.method_const else "") + {None: "", "&": "R", "&&": "O"}[method.method_ref_qualifier]


def mangle_member(owner, name, parameters, const=False, variadic=False, substitutions=None, conversion=None,
                  reference=None, special=None):
    """The symbol of a member. `special` is the code of a constructor or destructor."""
    substitutions = Substitutions(1) if substitutions is None else substitutions
    encoded = _nested_name(owner, lambda: special or encoded_member_name(name, parameters) if conversion is None
                           else "cv" + _mangle_type(conversion, substitutions), substitutions,
                           ("K" if const else "") + {None: "", "&": "R", "&&": "O"}[reference])
    return encoded + ("".join(_mangle_type(unqualified(t), substitutions)
                              for t in parameters) + ("z" if variadic else "") or "v")


def mangle_data_member(owner, name, substitutions):
    """The encoding of a data member whose address is a template argument."""
    return _nested_name(owner, lambda: encoded_member_name(name, ()), substitutions, "")


def _nested_name(owner, member_name, substitutions, qualifiers):
    local = local_entity(unqualified(owner))
    prefix = _mangle_type(unqualified(owner), substitutions)
    # Use the type owner's real namespace/template-prefix substitution order.
    # Only nested-name framing is removed; template-argument E remains intact.
    if prefix.startswith("N") and prefix.endswith("E"):
        prefix = prefix[1:-1]
    encoded_name = member_name()
    if local is None:
        return "_ZN" + qualifiers + prefix + encoded_name + "E"
    function, names, discriminator = local  # Itanium 5.1.6: the function comes first, and the discriminator last.
    return "_ZZ" + function + "EN" + qualifiers + "".join(names) + encoded_name + "E" + discriminator


class SpecializedMember(CppDiagnostic):
    """A definition of a member of a class template specialization that an explicit specialization replaces."""


def take_definition(definition, declared, coord):
    """Prepare a declared member for the definition of it that is read ([temp.expl.spec]/5, 14)."""
    specializing = getattr(getattr(definition.dtype, "instantiation", None), "specializing", None)
    if declared.explicitly_specialized and (specializing is None or declared.defined):
        raise SpecializedMember("cpp.redefinition", "this member already has an explicit specialization", coord)
    if specializing is not None:
        specializing(declared)


def declare_member_function(definition, symbol, const=False, outside=False, static=False, encode_name=True):
    if symbol.template_parameters:
        from pcc.frontends.cpp.member_templates import declare_member_template
        return declare_member_template(definition, symbol, const, outside, static)
    if static and (const or symbol.method_ref_qualifier):
        raise CppDiagnostic("cpp.static-member-cv", "a static member function cannot have cv-qualifiers or a ref-qualifier",
                            symbol.coord)
    scope = definition.scope
    group = scope.hide_tag(symbol.name)
    if group is not None and (group.kind != "function"
                              or getattr(group, "class_owner", None) is not definition.dtype):
        raise CppDiagnostic("cpp.redeclaration", "member function conflicts with a member", symbol.coord)
    if symbol.name == definition.dtype.name:
        raise CppDiagnostic("cpp.invalid-constructor", "a constructor cannot have a return type", symbol.coord)
    if group is not None:
        for previous in group.overloads:
            if previous.template_parameters or previous.used_member is not None:
                continue
            if previous.variadic != symbol.variadic:
                continue
            previous_static = getattr(previous, "method_static", False)
            if previous.parameters == symbol.parameters and (static or previous_static):
                if not outside and static != previous_static:
                    raise CppDiagnostic("cpp.static-nonstatic-overload",
                                        "static and non-static members cannot share an explicit signature", symbol.coord)
                if const:
                    raise CppDiagnostic("cpp.static-member-cv", "a static member function cannot have cv-qualifiers", symbol.coord)
            check_ref_qualifiers(previous, symbol, previous.parameters == symbol.parameters)
            if (previous.parameters != symbol.parameters or previous.method_const != const
                    or previous.method_ref_qualifier != symbol.method_ref_qualifier):
                continue
            if not same_type(previous.dtype, symbol.dtype):
                raise CppDiagnostic("cpp.conflicting-return-type", "member return type differs", symbol.coord)
            if not outside:
                raise CppDiagnostic("cpp.redeclaration", "a member cannot be declared twice in its class", symbol.coord)
            take_definition(definition, previous, symbol.coord)
            if previous.defined:
                raise CppDiagnostic("cpp.redefinition", "member function already defined", symbol.coord)
            if previous.constexpr_function != symbol.constexpr_function:
                raise CppDiagnostic("cpp.conflicting-constexpr", "function declarations must agree on constexpr",
                                    symbol.coord)
            previous.defined = True
            return previous
    if outside:
        raise CppDiagnostic("cpp.no-matching-member", "definition does not match a declared member function", symbol.coord)
    symbol.class_owner = definition.dtype
    symbol.method_const = const
    symbol.method_static = static
    symbol.access = definition.access
    symbol.owner = scope
    symbol.language_linkage = "C++"
    symbol.internal_linkage = definition.dtype.internal_linkage
    if encode_name:
        symbol.c_name = mangle_member(definition.dtype, symbol.name, symbol.parameters, const, symbol.variadic,
                                      conversion=symbol.conversion_type, reference=symbol.method_ref_qualifier)
    if group is None:
        group = Symbol(symbol.name, "function", symbol.coord)
        group.class_owner = definition.dtype
        # Check access on the selected overload, not the overload-set name.
        group.access = "public"
        scope.declare(group)
    group.overloads.append(symbol)
    return symbol


def check_ref_qualifiers(first, second, same_parameters):
    """[over.load]/2.3: with the same parameters, each function or none has a ref-qualifier."""
    if same_parameters and (first.method_ref_qualifier is None) != (second.method_ref_qualifier is None):
        raise CppDiagnostic("cpp.ref-qualifier-overload", "member functions with the same parameters cannot be "
                            "overloaded with and without a ref-qualifier", second.coord)


def accepting_object(methods, rvalue):
    """The functions whose object parameter binds an object of this value category.

    [over.match.funcs]/4-5: one without a ref-qualifier takes any object, and
    `const &` also takes an rvalue. [over.ics.rank]/3.2.3: `&&` is better then.
    The candidates that remain differ in the cv-qualification at most, which
    their pointer parameters rank.
    """
    from pcc.frontends.cpp.templates import type_key
    accepted = [method for method in methods if method.method_ref_qualifier is None or (
        method.method_ref_qualifier == "&&" or method.method_const if rvalue else method.method_ref_qualifier == "&")]
    moving = [method for method in accepted if method.method_ref_qualifier == "&&"] if rvalue else []

    def replaced(method):
        return method.method_ref_qualifier == "&" and any(
            other.method_const and list(map(type_key, other.parameters)) == list(map(type_key, method.parameters))
            and bool(other.template_parameters) == bool(method.template_parameters) for other in moving)
    return [method for method in accepted if not replaced(method)] if moving else accepted


def object_pointer_type(method):
    owner = ConstType(method.class_owner) if method.method_const else method.class_owner
    return PointerType(owner)


def select_member_overload(parser, group, object_expression, arguments, coord):
    """Shared implicit-object ranking, usable before body projection."""
    candidates = Symbol(group.name, "function", coord)
    for method in accepting_object(group.overloads, object_expression.rvalue_object):
        candidate = Symbol(method.name, "function", method.coord, dtype=method.dtype,
                           parameters=(object_pointer_type(method),) + method.parameters)
        candidate.neutral_object = getattr(method, "method_static", False)
        candidate.variadic = method.variadic
        candidate.deleted = getattr(method, "deleted", False)
        candidate.member_origin = method
        candidate.default_arguments = (None,) + tuple(getattr(method, "default_arguments", (None,) * len(method.parameters)))
        candidates.overloads.append(candidate)
    actuals = [object_expression] + arguments
    return resolve_overload(candidates, argument_types(actuals), parser.types,
                                coord, [arg.null_pointer for arg in actuals],
                                [arg.lvalue or arg.assignment_result for arg in actuals]).member_origin


def is_mixed_group(group):
    """Static and non-static overloads of one name ([over.match.funcs]/4)."""
    return len({bool(getattr(method, "method_static", False)) for method in group.overloads}) == 2


def require_nontemplate_mixed_call(parser, group, coord):
    if is_mixed_group(group) and (getattr(parser, 'class_template_method', None) is not None
                                  or getattr(parser, 'class_template_instance', None) is not None
                                  or parser.template_function is not None or parser.instantiating_template):
        raise CppDiagnostic("cpp.unsupported.mixed-static-overloads",
                            "mixed static/non-static overload sets in templates require dependent implicit-object ranking",
                            coord)


def call_named_member(parser, group, arguments, coord, virtual_dispatch=True, naming=None):
    """`f(args)` / `C::f(args)` naming a member function without an object. `naming` is the class C.

    [over.call.func]/3: the implied object is (*this) when a member function
    of C (or a class derived from it) is being defined, else a contrived
    object of type C; selecting a non-static member without (*this) is
    ill-formed."""
    from pcc.frontends.cpp.member_template_calls import active_definition
    if active_definition(parser):
        from pcc.frontends.cpp.member_template_patterns import pattern_named_call
        return pattern_named_call(parser, group, arguments, coord, virtual_dispatch)
    if is_static_group(group):
        return call_static_member(parser, group, arguments, coord, naming=naming)
    if not is_mixed_group(group):
        return call_member(parser, group, parser._implicit_object(group.class_owner, coord), arguments, coord,
                           virtual_dispatch=virtual_dispatch)
    require_nontemplate_mixed_call(parser, group, coord)
    try:
        object_expression = parser._implicit_object(group.class_owner, coord)
    except CppDiagnostic as error:
        if error.code not in ("cpp.nonstatic-member-without-object", "cpp.lambda-uncaptured"):
            raise
        object_expression, missing = None, error
    from pcc.frontends.cpp.parser import Expression
    contrived = object_expression or Expression(None, PointerType(group.class_owner))
    selected = select_member_overload(parser, group, contrived,
                                      [parser._decay_array(arg) for arg in arguments], coord)
    if getattr(selected, "method_static", False):
        return call_static_member(parser, single_overload(group, selected, coord), arguments, coord, naming=naming)
    if object_expression is None:
        raise missing
    return call_member(parser, single_overload(group, selected, coord), object_expression, arguments, coord,
                       virtual_dispatch=virtual_dispatch)


def check_static_access(scope, selected, naming, coord):
    """The access of a static member function named without an object, as a member of `naming` if that is given."""
    if naming is None or naming is selected.class_owner:
        scope.check_named_member_access(selected, coord)
        return
    from pcc.frontends.cpp.inheritance import require_member_access
    require_member_access(scope, selected, naming, None, coord)


def single_overload(group, selected, coord):
    """The already-selected candidate as its own set, so the shared call
    lowering re-selects exactly it."""
    selected_group = Symbol(group.name, "function", coord)
    selected_group.class_owner = group.class_owner
    selected_group.access = group.access
    selected_group.overloads = [selected]
    return selected_group


def call_member(parser, group, object_expression, arguments, coord, address_available=True,
                virtual_dispatch=True, object_class=None, naming_class=None, check_access=True):
    reject_pending('member receiver', coord, object_expression)
    require_nontemplate_mixed_call(parser, group, coord)
    virtual_dispatch = virtual_dispatch and not object_expression.exact_object
    if is_mixed_group(group):
        # x.f(args) / p->f(args): rank with the real object; a selected static
        # member evaluates and discards the object expression ([expr.ref]).
        selected = select_member_overload(parser, group, object_expression,
                                          [parser._decay_array(arg) for arg in arguments], coord)
        if getattr(selected, "method_static", False):
            return call_static_member(parser, single_overload(group, selected, coord), arguments, coord,
                                      object_expression.node)
        group = single_overload(group, selected, coord)
    if getattr(parser, 'class_template_method', None) is not None:
        from pcc.frontends.cpp.class_template_members import pattern_call
        return pattern_call(parser, group, object_expression, arguments, coord, False, address_available)
    if parser.template_function is not None or (parser.instantiating_template and getattr(parser, 'class_template_instance', None) is None
                                                and getattr(parser, 'member_template_instance', None) is None):
        raise CppDiagnostic("cpp.unsupported.member-templates", "member calls in templates require dependent lookup", coord)
    arguments = [parser._decay_array(arg) for arg in arguments]
    from pcc.frontends.cpp.member_template_calls import call as call_template, has_templates
    if has_templates(group):  # An operator expression names its member without a template-id.
        return call_template(parser, group, object_expression, arguments, coord, virtual_dispatch=virtual_dispatch)
    # Use the same partial-order conversion owner as ordinary overloads. The
    # implicit-object candidate is local; canonical explicit signatures remain
    # unchanged for redeclaration identity and ABI encoding.
    selected = select_member_overload(parser, group, object_expression, arguments, coord)
    parser._check_call_value_abi(selected, coord)
    # [class.protected] uses the original object type, before conversion to
    # the declaring base. Check the selected overload, not its public group.
    if object_class is None:
        object_class = object_expression.object_class
        if object_class is not None:
            naming_class = unqualified(unqualified(object_expression.dtype).pointee)
        else:
            object_class = unqualified(unqualified(object_expression.dtype).pointee)
    if not check_access:
        pass
    elif object_class is not selected.class_owner:
        from pcc.frontends.cpp.inheritance import require_member_access
        require_member_access(parser.scope, selected, naming_class or object_class, object_class, coord)
    else:
        parser.scope.check_member_access(selected, coord)
    from pcc.frontends.cpp.member_using import selected as used_member
    selected, object_expression = used_member(parser, selected, object_expression, coord)
    from pcc.frontends.cpp.class_template_members import request_body
    request_body(parser, selected, coord)
    if not address_available:
        raise CppDiagnostic("cpp.unsupported.member-object-address",
                            "dot member calls require shared address-only aggregate lowering", coord)
    from pcc.frontends.cpp.default_arguments import expand
    arguments = expand(parser, selected, arguments, coord)
    if getattr(selected, 'class_result_abi', None) is not None:
        from pcc.frontends.cpp.class_result_calls import selected_call
        from pcc.frontends.cpp.references import convert_call_arguments, materialize_arguments
        operands = arguments
        bound, arguments = materialize_arguments(parser, arguments, selected.parameters, coord,
                                                 result_type=selected.dtype)
        converted = convert_call_arguments(parser, arguments, selected.parameters, coord)
        if selected.variadic:
            from pcc.frontends.cpp.varargs import convert_ellipsis_arguments
            converted += convert_ellipsis_arguments(parser, arguments[len(selected.parameters):], coord)
        return selected_call(parser, selected, converted, coord, object_expression=object_expression,
                             temporaries=bound, virtual=virtual_dispatch and getattr(selected, "method_virtual", False))
    this_type = object_pointer_type(selected)
    # This is compiler-created storage, not a source local declaration.
    # Its initializer and explicit arguments may themselves name this_argument;
    # never let C point-of-declaration shadow the already-resolved C++ binding.
    name = parser._fresh_projection_name("__pcc_cpp_this_")
    temporary = parser._decl(name, this_type, coord,
                             parser._convert(object_expression, this_type, coord))
    from pcc.frontends.cpp.references import (
        check_bound_temporaries, convert_call_arguments, materialize_arguments,
    )
    operands = arguments
    bound, arguments = materialize_arguments(
        parser, arguments, selected.parameters, coord, result_type=selected.dtype)
    check_bound_temporaries(bound, selected.dtype, coord)
    converted = [c_ast.ID(name, coord)] + convert_call_arguments(parser, arguments, selected.parameters, coord)
    if selected.variadic:
        from pcc.frontends.cpp.varargs import convert_ellipsis_arguments
        converted += convert_ellipsis_arguments(parser, arguments[len(selected.parameters):], coord)
    function = c_ast.ID(selected.c_name, coord)
    if parser.unevaluated_depth:
        from pcc.frontends.cpp.exceptions import declare_nonthrowing
        declare_nonthrowing(parser, selected)
    if virtual_dispatch and getattr(selected, "method_virtual", False):
        # [class.virtual]/16: a qualified name suppresses the virtual call.
        from pcc.frontends.cpp.virtual_functions import callee
        function = callee(selected, c_ast.ID(name, coord), coord)
        if parser.unevaluated_depth and selected.nonthrowing:
            parser.nonthrowing_entries.append(function)
    call = c_ast.FuncCall(function, c_ast.ExprList(converted, coord), coord)
    # [expr.call]: postfix-expression (including object) precedes every
    # argument. Capture once before evaluating arguments; do not rely on C's
    # argument evaluation order, or repeat an effectful object expression.
    node = c_ast.StmtExpr(c_ast.Compound([temporary, *bound, call], coord), coord)
    fact = None
    from pcc.frontends.cpp.constant_calls import call_fact, exclude, names_object
    exclude(parser, selected)
    if (not isinstance(selected.dtype, ReferenceType) and not getattr(selected, "method_virtual", False)
            and names_object(parser, object_expression.node)):
        fact = call_fact(parser, selected, operands, coord)
    from pcc.frontends.cpp.references import call_result, ordinary_class_result_context
    return call_result(node, selected.dtype, coord, selected=selected,
                       allow_class=ordinary_class_result_context(parser), constant_fact=fact)


def is_static_group(group):
    """Every admitted overload set is homogeneous until object-rank support."""
    return bool(group.overloads) and all(getattr(method, "method_static", False)
                                         for method in group.overloads)


def call_static_member(parser, group, arguments, coord, discarded_base=None, check_access=True, naming=None):
    # [class.static.mfct]: no this parameter. [expr.ref]/[expr.call]: an
    # object-qualified postfix expression is still evaluated before arguments.
    require_nontemplate_mixed_call(parser, group, coord)

    if getattr(parser, 'class_template_method', None) is not None:
        from pcc.frontends.cpp.class_template_members import pattern_call
        if discarded_base is not None:
            raise CppDiagnostic('cpp.unsupported.member-templates', 'untyped discarded receiver cannot enter a method Pattern', coord)
        return pattern_call(parser, group, None, arguments, coord, True)
    if parser.template_function is not None or (parser.instantiating_template and getattr(parser, 'class_template_instance', None) is None
                                                and getattr(parser, 'member_template_instance', None) is None):
        raise CppDiagnostic("cpp.unsupported.member-templates",
                            "member calls in templates require dependent lookup", coord)
    arguments = [parser._decay_array(arg) for arg in arguments]
    selected = resolve_overload(group, argument_types(arguments), parser.types,
                                coord, [arg.null_pointer for arg in arguments],
                                [arg.lvalue or arg.assignment_result for arg in arguments])
    parser._check_call_value_abi(selected, coord)
    if check_access:
        check_static_access(parser.scope, selected, naming, coord)
    if parser.selected_calls is not None:
        parser.selected_calls.append((coord, selected))
    selected = selected.used_member or selected
    from pcc.frontends.cpp.class_template_members import request_body
    request_body(parser, selected, coord)
    from pcc.frontends.cpp.default_arguments import expand
    arguments = expand(parser, selected, arguments, coord)
    from pcc.frontends.cpp.references import (
        check_bound_temporaries, convert_call_arguments, materialize_arguments,
    )
    operands = arguments
    bound, arguments = materialize_arguments(
        parser, arguments, selected.parameters, coord, result_type=selected.dtype)
    converted = convert_call_arguments(parser, arguments, selected.parameters, coord)
    if selected.variadic:
        from pcc.frontends.cpp.varargs import convert_ellipsis_arguments
        converted += convert_ellipsis_arguments(parser, arguments[len(selected.parameters):], coord)
    if getattr(selected, 'class_result_abi', None) is not None:
        from pcc.frontends.cpp.class_result_calls import selected_call
        return selected_call(parser, selected, converted, coord, discarded_object=discarded_base, temporaries=bound)
    check_bound_temporaries(bound, selected.dtype, coord)
    node = c_ast.FuncCall(c_ast.ID(selected.c_name, coord), c_ast.ExprList(converted, coord), coord)
    if bound:
        node = c_ast.StmtExpr(c_ast.Compound([*bound, node], coord), coord)
    from pcc.frontends.cpp.constant_calls import call_fact, exclude
    exclude(parser, selected)
    fact = None
    if not isinstance(selected.dtype, ReferenceType) and (
            discarded_base is None or isinstance(discarded_base, c_ast.UnaryOp) and discarded_base.op == "&"
            and isinstance(discarded_base.expr, c_ast.ID)):  # Naming an object is no obstacle, reading one is.
        fact = call_fact(parser, selected, operands, coord)
    if discarded_base is not None:
        node = c_ast.ExprList([discarded_base, node], coord)
    from pcc.frontends.cpp.references import call_result, ordinary_class_result_context
    return call_result(node, selected.dtype, coord, selected=selected,
                       allow_class=ordinary_class_result_context(parser), constant_fact=fact)
