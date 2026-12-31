"""Allocation functions that a new- or delete-expression looks up.

N4659 [class.free], [expr.new]/9-25, [expr.delete]/9-10,
[basic.stc.dynamic.deallocation]/2, [over.oper]/10. A class can declare its own
`operator new` and `operator delete`, as static members with or without the
word. The name is looked up in the class of the object first, in its bases
too, and then in the global namespace. `::new` and `::delete` skip the class.

Overload resolution selects an allocation function for the size and the
placement arguments. A class of a greater alignment than `operator new`
guarantees also passes that alignment, if a function takes it. A usual
deallocation function takes the pointer, and can take the size and the
alignment. One of a class without the size comes first ([expr.delete]/10.3).

If the initialization throws, the storage is freed by the usual function, or for
placement arguments by the function whose other parameters have the same types.
That one receives the same values again, so they are kept in locals. If there
is no such function, nothing frees the storage.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.arrays import element_type
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constants import known
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.heap_allocation import DEFAULT_ALIGNMENT
from pcc.frontends.cpp.types import PointerType, ReferenceType, is_enum_type, unqualified


def class_functions(dtype, name, global_only):
    """What `name` finds in the class of the object or of the elements, and that class."""
    from pcc.frontends.cpp.base_graph import find_member
    owner = unqualified(element_type(dtype))
    if global_only or not is_class_type(owner) or owner.definition is None:
        return None, None
    group, _declaring = find_member(owner, name)
    return group, None if group is None else owner


def implicit_declaration(parser, name, coord):
    """[basic.stc.dynamic]/2: the global functions that each translation unit declares, as an overload set."""
    from pcc.frontends.cpp.heap_allocation import allocation_name, declare_function
    from pcc.frontends.cpp.sema import Symbol
    known_groups = parser.__dict__.setdefault("implicit_allocation_functions", {})
    if name in known_groups:
        return known_groups[name]
    size_type, array = c_size_type_name(parser.types.target_triple), name.endswith("[]")
    if name.startswith("operator new"):
        forms = [(allocation_name("new", array, size_type), PointerType("void"), (size_type,))]
    else:
        plain = "_ZdaPv" if array else "_ZdlPv"
        forms = [(plain, "void", (PointerType("void"),)),
                 (plain + allocation_name("delete", False, size_type)[-1], "void", (PointerType("void"), size_type))]
    group = known_groups[name] = Symbol(name, "function", coord)
    for c_name, result, parameters in forms:
        symbol = Symbol(name, "function", coord, dtype=result, parameters=parameters, c_name=c_name)
        symbol.nonthrowing, symbol.language_linkage = result == "void", "C++"
        symbol.default_arguments = [None] * len(parameters)
        group.overloads.append(symbol)
        declare_function(parser, c_name, result, parameters, coord)
    return group


def alignment_type(dtype):
    dtype = unqualified(dtype)
    return is_enum_type(dtype) and dtype.qualified_name == ("std", "align_val_t")


def _function(candidate):
    return candidate.used_member or candidate


def _usual(function, size_type):
    """[basic.stc.dynamic.deallocation]/2: whether it takes the size and the alignment, or None for another function."""
    if function.template_parameters or function.template_origin is not None or function.variadic:
        return None
    rest = [unqualified(parameter) for parameter in function.parameters[1:]]
    sized = bool(rest) and rest[0] == size_type
    aligned = len(rest) > sized and alignment_type(rest[sized])
    return (sized, aligned) if len(rest) == sized + aligned else None


def usual_deallocation(parser, dtype, array, alignment, global_only, coord, *, required=True, scope=None):
    """The function of the class that frees an object, checked for its use in `scope`. None: the global one."""
    name = "operator delete[]" if array else "operator delete"
    group, naming = class_functions(dtype, name, global_only)
    if group is None:
        return None
    size_type = c_size_type_name(parser.types.target_triple)
    found = [(form, candidate) for candidate in group.overloads
             if (form := _usual(_function(candidate), size_type)) is not None]
    if not found:
        if not required:
            return None
        raise CppDiagnostic("cpp.no-viable-overload", "class '" + naming.name + "' has no usual '" + name + "'", coord)
    over = alignment > DEFAULT_ALIGNMENT
    _form, selected = min(found, key=lambda item: (item[0][1] != over, item[0][0]))
    return _checked(parser, selected, naming, coord, scope)


def _checked(parser, selected, naming, coord, scope=None):
    """[class.free]/7: access is checked for the class that is named, not for the object at run time."""
    from pcc.frontends.cpp.class_template_members import request_body
    from pcc.frontends.cpp.deleted_functions import require_usable
    from pcc.frontends.cpp.members import check_static_access
    function = _function(selected)
    require_usable(function, coord)
    if naming is not None:
        check_static_access(parser.scope if scope is None else scope, selected, naming, coord)
    if function.template_origin is not None:
        from pcc.frontends.cpp.member_template_instances import request_selected
        return function if parser.unevaluated_depth else request_selected(parser, function, coord)
    request_body(parser, function, coord)
    return function


def takes_size(parser, dtype):
    """Whether the usual `operator delete[]` of the class needs the size of the array (Itanium C++ ABI 2.7)."""
    group, _naming = class_functions(dtype, "operator delete[]", False)
    if group is None:
        return False
    size_type = c_size_type_name(parser.types.target_triple)
    forms = [form for candidate in group.overloads
             if (form := _usual(_function(candidate), size_type)) is not None]
    return bool(forms) and all([sized for sized, _aligned in forms])


def free(parser, function, address, size, alignment, coord):
    """The call of a usual deallocation function. `address` is a C node of type void *."""
    arguments = [address]
    for parameter in function.parameters[1:]:
        if alignment_type(parameter):
            arguments.append(_converted(parser, parser._sizeof_result(alignment, coord).node, parameter, coord))
        else:
            arguments.append(size)
    return c_ast.FuncCall(c_ast.ID(function.c_name, coord), c_ast.ExprList(arguments, coord), coord)


def _converted(parser, node, dtype, coord):
    typename = c_ast.Typename(None, [], parser._scalar_type(None, unqualified(dtype), coord), coord)
    return c_ast.Cast(typename, node, coord)


class Allocation:
    """The function that a new-expression with these placement arguments calls, checked before the initializer.

    `naming` is the class whose member it is, or None for a global function.
    """

    def __init__(self, parser, dtype, array, group, naming, placement, alignment, global_only, coord):
        self.parser, self.dtype, self.array, self.naming, self.coord = parser, dtype, array, naming, coord
        self.global_only = global_only
        self.alignment, self.size_type = alignment, c_size_type_name(parser.types.target_triple)
        self.arguments, selected = self._select(group, placement)
        self.function = self._requested(selected)
        self.nonthrowing = self.function.nonthrowing
        self.kept, self.release_function = [], None

    def _size(self):
        from pcc.frontends.cpp.parser import Expression
        return Expression(c_ast.Constant("int", "0", self.coord), self.size_type)

    def _select(self, group, placement):
        """[expr.new]/12-14: overload resolution, first with the alignment if the default one is too small."""
        from pcc.frontends.cpp.array_references import argument_types
        from pcc.frontends.cpp.member_template_calls import has_templates, select
        from pcc.frontends.cpp.parser import Expression
        from pcc.frontends.cpp.sema import resolve_overload
        lists = [[self._size(), *placement]]
        if self.alignment > DEFAULT_ALIGNMENT:
            aligned = self._aligned_argument(group)
            if aligned is not None:
                lists.insert(0, [self._size(), aligned, *placement])
        for arguments in lists:
            try:
                if self.naming is not None and has_templates(group):
                    return arguments, select(self.parser, group, Expression(None, PointerType(self.naming)), arguments,
                                             self.coord)
                return arguments, resolve_overload(
                    group, argument_types(arguments), self.parser.types, self.coord,
                    [argument.null_pointer for argument in arguments],
                    [argument.lvalue or argument.assignment_result for argument in arguments])
            except CppDiagnostic as error:
                if error.code != "cpp.no-viable-overload" or arguments is lists[-1]:
                    raise

    def _aligned_argument(self, group):
        from pcc.frontends.cpp.parser import Expression
        for candidate in group.overloads:
            for parameter in _function(candidate).parameters[1:2]:
                if alignment_type(parameter):
                    dtype = unqualified(parameter)
                    node = _converted(self.parser, self.parser._sizeof_result(self.alignment, self.coord).node, dtype,
                                      self.coord)
                    return Expression(node, dtype, constant_fact=known(dtype, self.alignment, self.coord))
        return None

    def _requested(self, selected):
        self.parser._check_call_value_abi(selected, self.coord)
        return _checked(self.parser, selected, self.naming, self.coord)

    def reserved(self):
        """[new.delete.placement]: the global functions that return their argument, and that no program replaces."""
        function = self.function
        return (self.naming is None and not function.variadic and function.language_linkage == "C++"
                and function.nonthrowing and function.dtype == PointerType("void")
                and tuple(map(unqualified, function.parameters)) == (self.size_type, PointerType("void")))

    def place(self):
        """The storage that a reserved placement function returns."""
        return self.parser._convert(self.arguments[1], PointerType("void"), self.coord)

    def call(self, size):
        """The declarations before the call, and the call for the C node `size`."""
        from pcc.frontends.cpp.default_arguments import expand
        from pcc.frontends.cpp.references import check_bound_temporaries, convert_call_arguments, materialize_arguments
        parser, coord, function = self.parser, self.coord, self.function
        placed = len(function.parameters) > 1 + self._passes_alignment() or function.variadic
        self.release_function = self._matching() if placed else usual_deallocation(
            parser, self.dtype, self.array, self.alignment, self.global_only, coord, required=False)
        arguments = expand(parser, function, self.arguments, coord)
        bound, arguments = materialize_arguments(parser, arguments, function.parameters, coord)
        nodes = convert_call_arguments(parser, arguments, function.parameters, coord)
        if function.variadic:
            from pcc.frontends.cpp.varargs import convert_ellipsis_arguments
            nodes += convert_ellipsis_arguments(parser, arguments[len(function.parameters):], coord)
        nodes[0] = size
        if placed and self.release_function is not None:
            bound = [*bound, *self._keep(nodes)]
        else:
            check_bound_temporaries(bound, "void", coord)
        return bound, c_ast.FuncCall(c_ast.ID(function.c_name, coord), c_ast.ExprList(nodes, coord), coord)

    def _passes_alignment(self):
        return len(self.function.parameters) > 1 and alignment_type(self.function.parameters[1])

    def _keep(self, nodes):
        """Name the placement arguments, which the deallocation function receives again ([expr.new]/25)."""
        declarations = []
        for index, parameter in enumerate(self.function.parameters[1:], 1):
            if is_class_type(parameter):
                raise CppDiagnostic("cpp.unsupported.allocation", "a placement argument of class type by value "
                                    "with a matching deallocation function is not implemented", self.coord)
            name = self.parser._fresh_projection_name("__pcc_cpp_placement_argument_")
            stored = PointerType(parameter.referent) if isinstance(parameter, ReferenceType) else unqualified(parameter)
            declarations.append(self.parser._decl(name, stored, self.coord, nodes[index]))
            nodes[index] = c_ast.ID(name, self.coord)
            self.kept.append(name)
        return declarations

    def _matching(self):
        """[expr.new]/22-24: the placement deallocation function whose parameters after the first are the same."""
        from pcc.frontends.cpp.templates import same_type
        name = "operator delete[]" if self.array else "operator delete"
        group, naming = class_functions(self.dtype, name, self.global_only)
        if group is None:
            group = self.parser.scope.global_scope().names.get(name)
        if group is None:
            return None
        found, wanted = [], self.function.parameters[1:]
        for candidate in group.overloads:
            function = _function(candidate)
            if function.template_parameters:
                function = self._deduced(candidate)
                if function is None:
                    continue
            if (function.variadic == self.function.variadic and len(function.parameters) == len(wanted) + 1
                    and all(same_type(unqualified(first), unqualified(second))
                            for first, second in zip(function.parameters[1:], wanted))):
                found.append(candidate if function is _function(candidate) else function)
        if len(found) != 1:
            return None
        function, = found
        if (getattr(function, "class_owner", None) is None and len(function.parameters) == 2
                and unqualified(function.parameters[1]) == PointerType("void")):
            return None  # [new.delete.placement]/7: the reserved one does nothing.
        if function.variadic:
            raise CppDiagnostic("cpp.unsupported.allocation", "a variadic placement deallocation function is not "
                                "implemented", self.coord)
        form = _usual(_function(function), self.size_type)
        if form is not None and form[0] and (False, form[1]) not in [
                _usual(_function(candidate), self.size_type) for candidate in group.overloads]:
            raise CppDiagnostic("cpp.invalid-placement-function", "a usual deallocation function with a size matches this "
                                "placement allocation function", self.coord)  # [expr.new]/23
        return _checked(self.parser, function, naming, self.coord)

    def _deduced(self, candidate):
        """The specialization of a deallocation function template for the parameter types."""
        from pcc.frontends.cpp.member_template_calls import select
        from pcc.frontends.cpp.parser import Expression
        from pcc.frontends.cpp.sema import Symbol
        group = Symbol(candidate.name, "function", self.coord)
        group.class_owner, group.access, group.overloads = candidate.class_owner, "public", [candidate]
        arguments = [Expression(None, PointerType("void"))]
        for parameter in self.function.parameters[1:]:
            reference = isinstance(parameter, ReferenceType)
            arguments.append(Expression(None, parameter.referent if reference else parameter,
                                        reference and not parameter.rvalue))
        try:
            return select(self.parser, group, Expression(None, PointerType(candidate.class_owner)), arguments, self.coord)
        except CppDiagnostic as error:
            if error.code.startswith("cpp.unsupported"):
                raise
            return None

    def release(self, address, size):
        """The call that frees the storage at the C node `address`, or None."""
        function = self.release_function
        if function is None:
            return None
        if self.kept:
            arguments = [address, *[c_ast.ID(name, self.coord) for name in self.kept]]
            return c_ast.FuncCall(c_ast.ID(function.c_name, self.coord), c_ast.ExprList(arguments, self.coord), self.coord)
        return free(self.parser, function, address, size, self.alignment, self.coord)
