"""Pointers to non-static member functions.

N4659 [dcl.mptr], [expr.unary.op]/3-4, [conv.mem], [expr.mptr.oper]. Such a
pointer is a C record with the layout of Itanium C++ ABI 2.3: the function
address, or a virtual table offset, and an adjustment of `this`. x86-64 marks
a virtual function in the low bit of the first field. The Arm variant (32-bit
Arm and AArch64, on Darwin too) marks it in the low bit of the second field,
which holds twice the adjustment.

A call decodes both forms, because the value may come from another compiler.
`&C::f` has no adjustment, and for a virtual function it holds the offset of
its slot in the virtual table of `C`. The conversion to a pointer of a derived class adds the
offset of the base ([conv.mem]/2). `object.*pointer` has no value of its own: it can only be
called ([expr.mptr.oper]/6).

A pointer is null if its first field is zero and it marks no virtual function.
Equal pointers have equal fields, but the adjustment of a null one is ignored.

Targets with the Microsoft representation keep a diagnostic. data_member_pointers.py has the
values that point to data members.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import data_member_pointers as data
from pcc.frontends.cpp.classes import being_completed, is_class_type, require_complete
from pcc.frontends.cpp.constants import MEMBER_POINTER, POINTER, not_constant, pointer
from pcc.frontends.cpp.declarators import DeclaratorChunk, parse_cv_qualifiers
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.templates import dependent
from pcc.frontends.cpp.types import (
    ConstType, FunctionType, MemberPointerType, PointerType, array_type, function_type, member_pointer_type,
    qualify_const, unqualified,
)

RECORD = "__pcc_cpp_member_pointer"


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.member-pointers", message, coord)


def _arm_variant(parser, coord):
    from pcc.backend.self_backend_target_match import (
        is_aarch64_apple_triple, is_aarch64_linux_triple, is_wasm64_triple, is_x86_64_linux_triple,
    )
    triple = parser.types.target_triple
    # Itanium 2.3.2 marks a virtual function in the low bit of its address.
    # A function on wasm64 is a table number, which may be odd, so the mark
    # goes into the adjustment as on ARM.
    if is_aarch64_apple_triple(triple) or is_aarch64_linux_triple(triple) or is_wasm64_triple(triple):
        return True
    if not is_x86_64_linux_triple(triple):
        unsupported(coord, "the member pointer representation of this target is not implemented")
    return False


def separator_at(tokens, index):
    """The number of tokens of the `::` at `index`, or 0."""
    if tokens[index].value == "::":
        return 1
    first, second = tokens[index], tokens[index + 1] if index + 1 < len(tokens) else None
    adjacent = (second is not None and first.value == second.value == ":"
                and first.coord.line == second.coord.line and first.coord.column is not None
                and second.coord.column == first.coord.column + 1)
    return 2 if adjacent else 0


def nested_name_end(tokens, index):
    """The index of the last `::` and that after it, of the nested-name at `index`."""
    start = separator_at(tokens, index)
    index += start
    found = None
    if not start and tokens[index].value == "decltype" and tokens[index + 1].value == "(":
        from pcc.frontends.cpp.retained_templates import attribute_end
        index = attribute_end(tokens, index)
        length = separator_at(tokens, index)
        if not length:
            return None
        found = index, index + length
        index += length
    while tokens[index].kind == "ID":
        index += 1
        if tokens[index].value == "<":
            depth = 0
            while True:
                value = tokens[index].value
                if tokens[index].kind == "EOF" or value in (";", "{", "}"):
                    return found
                depth += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
                index += 1
                if depth <= 0:
                    break
        length = separator_at(tokens, index)
        if not length:
            break
        found = index, index + length
        index += length
    return found


def ahead(parser, index=None):
    """Whether `nested-name::*` starts at this token."""
    tokens = parser.cursor.tokens
    end = nested_name_end(tokens, parser.cursor.position if index is None else index)
    return end is not None and tokens[end[1]].value == "*"


def naming_type(parser, end):
    """The type before the last `::`, whose index is `end`; the cursor moves to it."""
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    cursor = parser.cursor
    tokens = cursor.tokens[cursor.position:end]
    if _qualified(tokens):
        tokens = [CppToken("typename", "typename", tokens[0].coord), *tokens]  # [temp.res]/3 does not ask for it here.
    parser.cursor = TokenCursor(tuple(tokens) + (CppToken("EOF", "", cursor.tokens[end].coord),))
    members, parser.dependent_member_types = parser.dependent_member_types, (
        parser.dependent_member_types or bool(_patterned(parser)))
    try:
        dtype = parser._type(check_lowering=False)
        if parser._peek().kind != "EOF":
            unsupported(parser._peek().coord, "this nested name of a member pointer is not implemented")
    finally:
        parser.cursor, parser.dependent_member_types = cursor, members
    cursor.position = end
    return unqualified(dtype)


def _qualified(tokens):
    """Whether these tokens before a `::*` are a nested name with a class around the named one."""
    depth = 0
    for index, token in enumerate(tokens):
        depth += {"<": 1, "(": 1, ">": -1, ")": -1, ">>": -2}.get(token.value, 0)
        if index and not depth and token.value in (":", "::"):
            return tokens[0].value != "decltype"
    return False


class OwnerReader:
    """Reads the `nested-name::*` operators of a declarator."""

    def __init__(self, parser):
        self.parser = parser

    def ahead(self, index=None):
        return ahead(self.parser, index)

    def take(self):
        parser = self.parser
        start = parser._peek()
        end, after = nested_name_end(parser.cursor.tokens, parser.cursor.position)
        owner = naming_type(parser, end)
        parser.cursor.position = after
        parser._expect("*")
        patterned = _patterned(parser)
        if not is_class_type(owner) and not (patterned and dependent(owner)):
            raise CppDiagnostic("cpp.not-a-class", "a member pointer requires a class", start.coord)
        chunk = DeclaratorChunk("member-pointer", start, parse_cv_qualifiers(parser.cursor))
        chunk.owner = owner
        return chunk


def _patterned(parser):
    """Whether the declaration being read is a pattern in which a template parameter can stand for the class."""
    return (parser.partial_template_patterns or parser.retained_signature
            or getattr(parser, "value_parameter_declarator", False))


def apply(parser, chunk, dtype, const):
    """The type `dtype (owner::*)(...)`, `const` as the function's qualifier."""
    if parser.parsing_template and not _patterned(parser) or parser.template_function is not None or parser.instantiating_template:
        unsupported(chunk.coord, "member pointers in this template definition are not implemented")
    if "volatile" in chunk.qualifiers:
        raise CppDiagnostic("cpp.unsupported.volatile", "volatile access lowering is not implemented", chunk.coord)
    _arm_variant(parser, chunk.coord)
    if function_type(dtype):
        parser.uses_member_pointers = True
        dtype = unqualified(dtype)
    else:
        dtype = data.member_type(dtype, chunk.coord)
    result = MemberPointerType(chunk.owner, dtype, const)
    return qualify_const(result) if "const" in chunk.qualifiers else result


def c_type(name, dtype, qualifiers, coord):
    if data.data_pointer(dtype):
        return data.c_type(name, qualifiers, coord)
    return c_ast.TypeDecl(name, qualifiers, c_ast.Struct(RECORD, None, coord), coord)


def c_declaration(coord):
    """The record that every member pointer of the unit has."""
    function = c_ast.Decl("function", [], [], [], c_ast.PtrDecl(
        [], c_ast.TypeDecl("function", [], c_ast.IdentifierType(["void"], coord), coord), coord), None, None, coord)
    adjustment = c_ast.Decl("adjustment", [], [], [], c_ast.TypeDecl(
        "adjustment", [], c_ast.IdentifierType(["long"], coord), coord), None, None, coord)
    return c_ast.Decl(None, [], [], [], c_ast.Struct(RECORD, [function, adjustment], coord), None, None, coord)


def parse_address(parser, coord):
    """`&C::f` or `&C::m` with the `&` consumed, if a non-static member follows."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    end = nested_name_end(tokens, start)
    if end is None:
        return None
    from pcc.frontends.cpp.operators import name_end
    operator = tokens[end[1]].value == "operator"
    after = name_end(tokens, end[1]) if operator else end[1] + 1
    if (tokens[end[1]].kind != "ID" and not operator
            or tokens[after].value in ("(", "<", ".", "->", "[", "++", "--")):
        return None
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        return None
    try:
        with parser.cursor.tentative():
            owner = naming_type(parser, end[0])
    except CppDiagnostic:
        return None  # A namespace, or a name whose own parser explains the error.
    if not is_class_type(owner):
        return None
    member = tokens[end[1]]
    owner = unqualified(owner)
    reading = being_completed(owner) and owner.definition is not None  # [class.mem]/6: the members so far.
    if not reading:
        require_complete(owner, member.coord)
    from pcc.frontends.cpp.inheritance import find_member, require_member_access
    group, declaring = find_member(owner, "".join(
        [token.value for token in tokens[end[1]:after]]) if operator else member.value)
    if group is not None and group.kind == "member" and not getattr(group, "static_member", False):
        parser.cursor.position = after
        require_member_access(parser.scope, group, owner, owner, member.coord)
        _arm_variant(parser, member.coord)
        if group.used_member is not None:
            group = group.used_member
            declaring = group.class_owner
        if reading and not declaring.complete:
            unsupported(member.coord, "the offset of a member of a class that is not complete is not known")
        return data.address(parser, group, declaring, coord)
    if group is None or group.kind != "function" or all(
            getattr(candidate, "method_static", False) for candidate in group.overloads):
        return None
    parser.cursor.position = after
    if len(group.overloads) != 1 or group.overloads[0].template_parameters:
        from pcc.frontends.cpp.overload_sets import OverloadSet
        from pcc.frontends.cpp.parser import Expression
        _arm_variant(parser, member.coord)
        return Expression(c_ast.ID(group.c_name, coord), OverloadSet(parser, group, owner, declaring), symbol=group)
    return selected_member(parser, group.overloads[0], owner, declaring, member.coord)


def selected_member(parser, selected, owner, declaring, coord):
    """The value `&C::f` for the class `owner` that names the function, which `declaring` declares."""
    from pcc.frontends.cpp.inheritance import require_member_access
    if declaring is owner:
        parser.scope.check_member_access(selected, coord)
    else:
        require_member_access(parser.scope, selected, owner, None, coord)
    if selected.used_member is not None:
        selected = selected.used_member
        declaring = selected.class_owner
    if selected.variadic:
        unsupported(coord, "member functions with an ellipsis are not implemented here")
    from pcc.frontends.cpp.deduced_results import use
    use(selected, coord)
    from pcc.frontends.cpp.function_pointers import require_class_operands
    require_class_operands(parser, (selected.dtype,) + selected.parameters, coord)
    _arm_variant(parser, coord)
    parser.uses_member_pointers = True
    if not getattr(selected, "method_virtual", False):  # The table that a call reads refers to a virtual one.
        if selected.template_origin is not None:
            from pcc.frontends.cpp.member_template_instances import request_selected
            parser._check_call_value_abi(selected, coord)
            selected = request_selected(parser, selected, coord)
        else:
            from pcc.frontends.cpp.class_template_members import request_body
            request_body(parser, selected, coord)
    dtype = MemberPointerType(declaring, FunctionType(
        selected.dtype, selected.parameters, form=(bool(selected.nonthrowing), (), selected.method_ref_qualifier or "")),
        selected.method_const)
    return constant(parser, selected, dtype, coord)


def constant(parser, selected, dtype, coord):
    """The value `&C::f` or `&C::m` of the member `selected`, or null when it is None."""
    if data.data_pointer(dtype):
        return data.constant(parser, selected, dtype, coord)
    parser.uses_member_pointers = True
    if getattr(selected, "method_virtual", False):
        result = _virtual(parser, selected, dtype, coord)
    else:
        if selected is not None:
            parser.lowered.addressed[selected.c_name] = selected
        result = _value(parser, None if selected is None else c_ast.ID(selected.c_name, coord), dtype, coord)
    result.member_function = selected
    return result


def _virtual(parser, selected, dtype, coord):
    """Itanium C++ ABI 2.3.2: the offset of the slot, and the mark of a virtual function."""
    if getattr(selected, "virtual_index", None) is None:
        unsupported(coord, "the virtual table of a class that is not complete is not known")
    from pcc.frontends.cpp.size_queries import object_layout
    offset = selected.virtual_index * object_layout(PointerType("void"), parser.types, coord).size
    arm = _arm_variant(parser, coord)
    return _value(parser, c_ast.Constant("int", str(offset if arm else offset + 1), coord), dtype, coord, int(arm))


def _value(parser, function, dtype, coord, adjustment=0):
    """A member pointer prvalue: `function`, or null when it is None, and the adjustment of its object."""
    fields = c_ast.InitList([
        c_ast.Cast(_void_pointer(coord), function if function is not None else c_ast.Constant("int", "0", coord),
                   coord),
        c_ast.Constant("int", str(adjustment), coord),
    ], coord)
    result = _held(parser, fields, dtype, coord)
    result.member_pointer_constant = fields
    return result


def _held(parser, fields, dtype, coord):
    from pcc.frontends.cpp.parser import Expression
    name = parser._fresh_projection_name("__pcc_cpp_member_")
    node = c_ast.StmtExpr(c_ast.Compound([
        parser._decl(name, dtype, coord, fields), c_ast.ID(name, coord)], coord), coord)
    return Expression(node, dtype, constant_fact=not_constant(dtype, MEMBER_POINTER, coord))


def _typename(declaration, coord):
    return c_ast.Typename(None, [], declaration, coord)


def _void_pointer(coord):
    return _typename(c_ast.PtrDecl([], c_ast.TypeDecl(None, [], c_ast.IdentifierType(["void"], coord), coord), coord),
                     coord)


def _long(node, coord):
    return c_ast.Cast(_typename(c_ast.TypeDecl(None, [], c_ast.IdentifierType(["long"], coord), coord), coord),
                      node, coord)


def _field(name, member, coord):
    return c_ast.StructRef(c_ast.ID(name, coord), ".", c_ast.ID(member, coord), coord)


def convert(parser, expression, dtype, coord):
    """The implicit conversions to or from a member pointer ([conv.mem], [conv.bool])."""
    from pcc.frontends.cpp.function_pointers import select
    expression = select(parser, expression, dtype, coord)
    source = unqualified(expression.dtype)
    if data.data_pointer(dtype):
        return data.convert(parser, expression, dtype, coord)
    if member_pointer_type(dtype):
        if expression.null_pointer or source == "nullptr":
            return _value(parser, None, dtype, coord).node
        if source == dtype or (member_pointer_type(source) and source.owner == dtype.owner
                               and data.convertible(source, unqualified(dtype)) and function_type(source.function)):
            parser._require_value(expression)
            return expression.node
        if _of_base(source, unqualified(dtype)):
            return _of_derived(parser, expression, unqualified(dtype), coord).node
        raise CppDiagnostic("cpp.invalid-conversion", "this value does not convert to the member pointer type", coord)
    if unqualified(dtype) == "bool":
        return tested(parser, expression, coord).node
    raise CppDiagnostic("cpp.invalid-conversion", "a member pointer does not convert to this type", coord)


def _of_base(source, target):
    """Whether [conv.mem]/2 converts this pointer to a member function of a base class."""
    from pcc.frontends.cpp.inheritance import derived_to_base
    return (member_pointer_type(source) and function_type(source.function) and data.convertible(source, target)
            and derived_to_base(target.owner, source.owner))


def _of_derived(parser, expression, dtype, coord):
    """The pointer to a member function of a base class as one of the class of `dtype`: the object moves to its base."""
    distance = data.base_distance(parser, dtype.owner, unqualified(expression.dtype).owner, coord)
    return _moved(parser, expression, dtype, distance, coord)


def _moved(parser, expression, dtype, distance, coord):
    """The pointer `expression` with `distance` added to its adjustment, as one of type `dtype`."""
    from pcc.frontends.cpp.parser import Expression
    parser._require_value(expression)
    distance *= 2 if _arm_variant(parser, coord) else 1  # The low bit marks a virtual function there.
    fields = getattr(expression, "member_pointer_constant", None)
    if fields is not None:
        return _value(parser, fields.exprs[0].expr, dtype, coord, int(fields.exprs[1].value) + distance)
    name = parser._fresh_projection_name("__pcc_cpp_member_")
    return Expression(c_ast.StmtExpr(c_ast.Compound([
        parser._decl(name, dtype, coord, expression.node),
        c_ast.Assignment("+=", _field(name, "adjustment", coord), c_ast.Constant("int", str(distance), coord), coord),
        c_ast.ID(name, coord)], coord), coord), dtype, constant_fact=not_constant(dtype, MEMBER_POINTER, coord))


def cast(parser, target, expression, coord, style):
    """[expr.static.cast]/4,12: an implicit conversion, or one to a pointer to a member of a base class."""
    from pcc.frontends.cpp.function_pointers import select
    expression = select(parser, expression, target, coord)
    source = unqualified(expression.dtype)
    if target == "bool":
        return tested(parser, expression, coord)
    if not member_pointer_type(target):
        raise CppDiagnostic("cpp.invalid-conversion", "a member pointer does not convert to this type", coord)
    if expression.null_pointer or source == "nullptr":
        return constant(parser, None, target, coord)
    if not member_pointer_type(source):
        raise CppDiagnostic("cpp.invalid-conversion", "this value does not convert to the member pointer type", coord)
    owners = source.owner, target.owner
    if data.convertible(source, target):
        distance = 0 if owners[0] == owners[1] else data.base_distance(parser, target.owner, source.owner, coord)
    elif data.convertible(MemberPointerType(owners[1], source.function, source.const),
                          MemberPointerType(owners[0], target.function, target.const)):
        distance = -data.base_distance(parser, source.owner, target.owner, coord)
    elif style == "static_cast":
        raise CppDiagnostic("cpp.invalid-conversion", "this member pointer does not convert to the type", coord)
    else:
        unsupported(coord, "a reinterpret_cast of a member pointer is not implemented")
    return (data.moved if data.data_pointer(target) else _moved)(parser, expression, target, distance, coord)


def tested(parser, expression, coord):
    """[conv.bool]: whether the pointer is not null."""
    from pcc.frontends.cpp.parser import Expression
    parser._require_value(expression)
    if data.data_pointer(expression.dtype):
        return data.tested(parser, expression, coord)
    name = parser._fresh_projection_name("__pcc_cpp_member_")
    held = parser._decl(name, unqualified(expression.dtype), coord, expression.node)
    return Expression(c_ast.StmtExpr(c_ast.Compound([held, c_ast.BinaryOp(
        "!=", _nonzero(parser, name, coord), c_ast.Constant("int", "0", coord), coord)], coord), coord), "bool",
        constant_fact=not_constant("bool", MEMBER_POINTER, coord))


def _nonzero(parser, name, coord):
    """A number that is zero if the pointer in this variable is null."""
    function = c_ast.UnaryOp("!", c_ast.UnaryOp("!", _field(name, "function", coord), coord), coord)
    if not _arm_variant(parser, coord):
        return function
    return c_ast.BinaryOp("|", function, c_ast.BinaryOp(
        "&", _field(name, "adjustment", coord), c_ast.Constant("int", "1", coord), coord), coord)


def binary(parser, operator, left, right, coord):
    """[expr.eq]/4: `==` and `!=`, the only operators that take a member pointer itself."""
    from pcc.frontends.cpp.parser import Expression
    if data.data_pointer(left.dtype) or data.data_pointer(right.dtype):
        return data.binary(parser, operator, left, right, coord)
    dtype = unqualified((left if member_pointer_type(left.dtype) else right).dtype)
    if member_pointer_type(right.dtype) and data.convertible(dtype, unqualified(right.dtype)):
        # [expr.type]/4: the composite member pointer type.
        dtype = unqualified(right.dtype)
    others = [operand for operand in (left, right) if unqualified(operand.dtype) != dtype]
    if operator not in ("==", "!=") or any(
            not (operand.null_pointer or unqualified(operand.dtype) == "nullptr"
                 or member_pointer_type(operand.dtype) and data.convertible(unqualified(operand.dtype), dtype))
            for operand in others):
        if operator in ("==", "!=") and all(member_pointer_type(operand.dtype) for operand in (left, right)):
            unsupported(coord, "comparing member pointers of different types is not implemented")
        raise CppDiagnostic("cpp.invalid-operands", "this operator does not accept a member pointer", coord)
    names = [parser._fresh_projection_name("__pcc_cpp_member_") for _ in range(2)]
    held = [parser._decl(name, dtype, coord, convert(parser, operand, dtype, coord))
            for name, operand in zip(names, (left, right))]

    def same(member):
        return c_ast.BinaryOp("==", _field(names[0], member, coord), _field(names[1], member, coord), coord)

    null = c_ast.BinaryOp("==", _nonzero(parser, names[0], coord), _nonzero(parser, names[1], coord), coord)
    null = c_ast.BinaryOp("&&", null, c_ast.UnaryOp("!", _nonzero(parser, names[0], coord), coord), coord)
    equal = c_ast.BinaryOp("||", null, c_ast.BinaryOp("&&", same("function"), same("adjustment"), coord), coord)
    result = equal if operator == "==" else c_ast.UnaryOp("!", equal, coord)
    return Expression(c_ast.StmtExpr(c_ast.Compound([*held, result], coord), coord), "bool",
                      constant_fact=not_constant("bool", MEMBER_POINTER, coord))


def constant_fields(parser, expression, dtype, coord):
    """The initializer of a static object that holds this value."""
    expression = _constant_operand(parser, expression, coord)
    if data.data_pointer(dtype):
        return data.constant_fields(parser, expression, dtype, coord)
    parser._convert(expression, dtype, coord)
    if expression.null_pointer or unqualified(expression.dtype) == "nullptr":
        return _value(parser, None, unqualified(dtype), coord).member_pointer_constant
    if _of_base(unqualified(expression.dtype), unqualified(dtype)):
        expression = _of_derived(parser, expression, unqualified(dtype), coord)
    fields = getattr(expression, "member_pointer_constant", None)
    if fields is None:
        raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                            "a static member pointer requires `&C::f` or a null constant", coord)
    return fields


def _constant_operand(parser, expression, coord):
    """The value of the constexpr object that `expression` names, if it does."""
    symbol = expression.symbol
    if (getattr(expression, "member_pointer_constant", None) is not None or not member_pointer_type(expression.dtype)
            or symbol is None or not getattr(symbol, "constexpr_object", False)):
        return expression
    fields = parser.lowered.initializer(symbol)
    if fields is None:
        return expression
    result = constant_member(parser, fields, unqualified(expression.dtype), coord)
    result.constant_fact = expression.constant_fact
    return result


def designated(expression, dtype, coord):
    """The fact of a constant that is null or `&C::f`, for a pointer to a member of `C` itself."""
    fact = expression.constant_fact
    if fact is not None and fact.status == POINTER:
        return pointer(dtype, fact.value, coord)
    if expression.null_pointer or unqualified(expression.dtype) == "nullptr":
        return pointer(dtype, None, coord)
    member = getattr(expression, "member_function", None)
    if member is None or unqualified(expression.dtype).owner != unqualified(dtype).owner:
        return None
    return pointer(dtype, member, coord)


def constant_member(parser, fields, dtype, coord):
    """The value of a constant with these C fields (constant_fields)."""
    if data.data_pointer(dtype):
        return data.constant_member(fields, dtype, coord)
    result = _held(parser, fields, unqualified(dtype), coord)
    result.member_pointer_constant = fields
    return result


class BoundMemberType:
    """The type of `object.*pointer`, which is not a type of any value."""

    def __init__(self, dtype):
        self.dtype = dtype


def operator_ahead(parser):
    """Whether the token `.*` or `->*` follows."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    first, second = tokens[index], tokens[index + 1] if index + 1 < len(tokens) else None
    return (first.value in (".", "->") and second is not None and second.value == "*"
            and first.coord.line == second.coord.line and first.coord.column is not None
            and second.coord.column == first.coord.column + len(first.value))


def bind(parser, left, coord):
    """[expr.mptr.oper]: the operator and its right operand after `left`."""
    operator = parser.cursor.take()
    parser.cursor.take()
    right = parser._unary()
    if parser.template_function is not None or parser.parsing_template or parser.instantiating_template:
        unsupported(coord, "member pointers in this template definition are not implemented")
    if operator.value == "->":
        if is_class_type(left.dtype):
            unsupported(coord, "an overloaded operator->* is not implemented")
        left = parser._unary_expression("*", left, coord)
    if not member_pointer_type(right.dtype):
        raise CppDiagnostic("cpp.invalid-operands", "the right operand must be a pointer to member", coord)
    if not is_class_type(left.dtype):
        raise CppDiagnostic("cpp.invalid-operands", "the left operand must have class type", coord)
    require_complete(left.dtype, coord)
    # [expr.mptr.oper] Check the original category before materialization
    # or base adjustment turns the object into an addressable lvalue.
    member = unqualified(right.dtype)
    if function_type(member.function):
        qualifier = member.function.form[2]
        if (qualifier == "&&" and left.lvalue) or (qualifier == "&" and not member.const and not left.lvalue):
            raise CppDiagnostic("cpp.invalid-operands", "object does not match the member function ref-qualifier",
                                coord)
    result = _designated_by(parser, left, right, coord)
    if not callable_member(result):
        from pcc.frontends.cpp.class_temporaries import keep_object
        keep_object(result, left, lambda held: _designated_by(parser, held, right, coord), coord)
    return result


def _designated_by(parser, left, right, coord):
    if left.xvalue_object is not None:
        from pcc.frontends.cpp.references import object_of_xvalue
        return _of_xvalue(_designated(parser, object_of_xvalue(left), right, coord), coord)
    if not left.lvalue:
        return _of_temporary(parser, left, right, coord)
    return _designated(parser, left, right, coord)


def _of_xvalue(result, coord):
    """[expr.mptr.oper]/6: a data member of an xvalue is an xvalue. A bound function keeps its object."""
    if callable_member(result):
        return result
    from pcc.frontends.cpp.references import xvalue
    return xvalue(result, coord)


def _of_temporary(parser, left, right, coord):
    """The member of a class prvalue, which its full-expression keeps."""
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_temporaries import through_object
    from pcc.frontends.cpp.class_values import through_temporary
    keep, bound = through_object if pending_node(left.node) else through_temporary, []

    def use(held):
        result = _designated(parser, held, right, coord)
        if not callable_member(result):
            return result
        bound.append(result)
        return result.bound_member[0]

    result = keep(parser, left, coord, use)
    if bound:
        bound[0].bound_member = result, bound[0].bound_member[1]
        return bound[0]
    return _of_xvalue(result, coord) if result.lvalue else result


def _designated(parser, left, right, coord):
    """What the member pointer `right` designates in the class lvalue `left`."""
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(right.dtype)
    if unqualified(left.dtype) is not unqualified(dtype.owner):
        from pcc.frontends.cpp.inheritance import base_subobject, derived_to_base, require_accessible_base
        if not derived_to_base(left.dtype, dtype.owner):
            raise CppDiagnostic("cpp.invalid-operands", "the object is not of the member pointer's class", coord)
        require_accessible_base(parser.scope, unqualified(left.dtype), unqualified(dtype.owner), coord)
        left = base_subobject(parser, left, unqualified(dtype.owner), coord)
    if data.data_pointer(dtype):
        return data.select(parser, left, right, coord)
    if isinstance(left.dtype, ConstType) and not dtype.const:
        raise CppDiagnostic("cpp.no-viable-overload",
                            "a const object requires a pointer to a const member function", coord)
    # The only use is the call `(object.*pointer)(arguments)`.
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value == ")":
        index += 1
    if index == parser.cursor.position or tokens[index].value != "(":
        raise CppDiagnostic("cpp.member-function-use", "a bound member function can only be called", coord)
    result = Expression(left.node, BoundMemberType(dtype))
    result.bound_member = parser._unary_expression("&", left, coord), right
    return result


def callable_member(expression):
    return getattr(expression, "bound_member", None) is not None


def call(parser, expression, coord):
    """Call the bound member; the opening parenthesis is already consumed."""
    arm = _arm_variant(parser, coord)
    receiver, pointer = expression.bound_member
    arguments = parser._call_arguments()
    dtype = unqualified(pointer.dtype)
    owner = qualify_const(dtype.owner) if dtype.const else dtype.owner
    this_type = PointerType(owner)
    parameters = (this_type,) + dtype.function.parameters
    names = [parser._fresh_projection_name("__pcc_cpp_member_") for _ in range(4)]
    base, value, this, callee = names

    def constant(number):
        return c_ast.Constant("int", str(number), coord)

    def pointer_to(declaration):
        return _typename(c_ast.PtrDecl([], declaration, coord), coord)

    def char_pointer(name=None):
        return c_ast.PtrDecl([], c_ast.TypeDecl(name, [], c_ast.IdentifierType(["char"], coord), coord), coord)

    def adjustment():
        return _field(value, "adjustment", coord)

    shifted = c_ast.BinaryOp(">>", adjustment(), constant(1), coord) if arm else adjustment()
    function = _long(_field(value, "function", coord), coord)
    marked = c_ast.BinaryOp("&", adjustment() if arm else function, constant(1), coord)
    offset = function if arm else c_ast.BinaryOp("-", function, constant(1), coord)
    table = c_ast.UnaryOp("*", c_ast.Cast(pointer_to(char_pointer()), c_ast.ID(this, coord), coord), coord)
    slot = c_ast.UnaryOp("*", c_ast.Cast(
        pointer_to(c_ast.PtrDecl([], c_ast.TypeDecl(None, [], c_ast.IdentifierType(["void"], coord), coord), coord)),
        c_ast.BinaryOp("+", table, offset, coord), coord), coord)
    target = PointerType(dtype.function.rebuilt(dtype.function.result, parameters))
    declarations = [
        # [expr.mptr.oper]/4: the object, then the pointer, then the arguments.
        c_ast.Decl(base, [], [], [], char_pointer(base), c_ast.Cast(
            _typename(char_pointer(), coord), receiver.node, coord), None, coord),
        parser._decl(value, dtype, coord, pointer.node),
        parser._decl(this, this_type, coord, c_ast.Cast(
            _typename(parser._scalar_type(None, this_type, coord), coord),
            c_ast.BinaryOp("+", c_ast.ID(base, coord), shifted, coord), coord)),
        parser._decl(callee, target, coord, c_ast.Cast(
            _typename(parser._scalar_type(None, target, coord), coord),
            c_ast.TernaryOp(marked, slot, _field(value, "function", coord), coord), coord)),
    ]
    from pcc.frontends.cpp.parser import Expression
    candidate = Symbol(callee, "function", coord, dtype=dtype.function.result, parameters=parameters)
    candidate.nonthrowing = dtype.function.nothrow
    from pcc.frontends.cpp.function_pointers import plan_result
    plan_result(parser, candidate, coord)
    group = Symbol(callee, "function", coord)
    group.overloads = [candidate]
    self_argument = Expression(c_ast.ID(this, coord), this_type)
    return parser._call_expression(group, [self_argument, *arguments], coord, callee=declarations)
