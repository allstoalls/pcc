"""Type records, and the expressions that ask for the dynamic type of an object.

N4659 [expr.typeid], [expr.dynamic.cast], [type.info]. A type that is thrown,
caught, named by typeid or that has virtual tables has a record in each unit
that uses it. Records are equal if their names are. The name is the Itanium
encoding of the type; a type without external linkage has a name that no other
unit can equal. The record of a class lists its direct bases with their places,
so the runtime of exception_runtime.py can find a base subobject of any object.

The word before the virtual table of an object refers to the record of its
type (virtual_tables.py). A std::type_info object is a record.

Not implemented: the virtual destructor of std::type_info.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.constants import not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_runtime import RECORDS, available
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, Substitutions, VolatileType, array_type, const_qualified, function_type,
    is_enum_type, unqualified,
)
from pcc.ir.unwinding import words

FUNCTIONS = """
void *__pcc_cxx_allocate_exception(unsigned long);
void __pcc_cxx_free_exception(void *);
void __pcc_cxx_throw(void *, const struct __pcc_cxx_type *, void (*)(void *));
void __pcc_cxx_rethrow(void);
void *__pcc_cxx_match(void *, const struct __pcc_cxx_type *);
void *__pcc_cxx_begin_catch(void *);
void __pcc_cxx_end_catch(void);
void *__pcc_cxx_dynamic_cast(const void *, const void *, const void *);
void *__pcc_cxx_dynamic_cast_reference(const void *, const void *, const void *);
const void *__pcc_cxx_typeid(const void *);
"""


def internal(dtype):
    """Whether another unit can have a different type with the same encoding."""
    dtype = unqualified(dtype)
    if isinstance(dtype, (PointerType, ReferenceType)):
        return internal(dtype.pointee if isinstance(dtype, PointerType) else dtype.referent)
    if array_type(dtype):
        return internal(dtype.element)
    if function_type(dtype):
        return any([internal(part) for part in (dtype.result, *dtype.parameters)])
    if not is_class_type(dtype) and not is_enum_type(dtype):
        return False
    arguments = getattr(dtype, "template_arguments", None) or ()
    return bool(dtype.internal_linkage) or any(
        [internal(argument) for argument in arguments if is_class_type(argument) or is_enum_type(argument)
         or isinstance(argument, PointerType)])


class TypeRecords:
    """The records that this unit refers to."""

    def __init__(self, target_triple=""):
        self.target_triple = target_triple
        self.names = {}
        self.text = {}  # (the names that it refers to, the definition) of each record.
        self.published = set()
        self.functions = False  # Whether the unit calls the runtime.

    def _bases(self, parser, dtype, name, used):
        """The definition of the list of the direct bases, and the reference to it."""
        from pcc.frontends.cpp.base_layout import offset
        from pcc.frontends.cpp.virtual_tables import base_offset_position
        definition = dtype.definition
        if definition is None or not definition.bases or not dtype.complete:
            return "", "0"
        rows = []
        for specifier in definition.bases:
            base = unqualified(specifier.dtype)
            used.append(self.name(parser, base))
            place = (base_offset_position(dtype, base) if specifier.virtual
                     else offset(definition, base))
            rows.append("{&%s, %d, %d, %d}" % (used[-1], place, specifier.virtual, specifier.access == "public"))
        return ("static const struct __pcc_cxx_base %s_bases[] = {%s, {0, 0, 0, 0}};\n" % (name, ", ".join(rows)),
                name + "_bases")

    def name(self, parser, dtype):
        """The C object that describes `dtype` without its own cv-qualifiers."""
        from pcc.frontends.cpp.template_abi import mangle_template_type
        from pcc.frontends.cpp.templates import type_key
        dtype = unqualified(dtype)
        key = type_key(dtype)
        if key in self.names:
            return self.names[key]
        name = self.names[key] = "__pcc_cxx_type_" + str(len(self.names))
        kind, qualifiers, pointee, bases, before, used = 0, 0, "0", "0", "", []
        if is_class_type(dtype):
            kind = 1
            before, bases = self._bases(parser, dtype, name, used)
        elif isinstance(dtype, PointerType):
            kind, inner = 2, dtype.pointee
            while isinstance(inner, (ConstType, VolatileType)):
                qualifiers |= 1 if isinstance(inner, ConstType) else 2
                inner = inner.base
            if function_type(inner) and inner.nothrow:
                qualifiers, inner = qualifiers | 4, inner.formed(nothrow=False)
            used.append(self.name(parser, inner))
            pointee = "&" + used[-1]
        elif dtype == "void":
            kind = 3
        elif dtype == "nullptr":
            kind = 4
        elif function_type(dtype):
            kind = 5
        encoded = "Dn" if kind == 4 else mangle_template_type(dtype, Substitutions())
        self.text[name] = used, '%sstatic const struct __pcc_cxx_type %s = {"%s%s", %d, %d, %s, %s};\n' % (
            before, name, "*" if internal(dtype) else "", encoded, kind, qualifiers, pointee, bases)
        return name

    def declarations(self, unit):
        """The records that the unit still refers to, each after those that it names."""
        from pcc.frontends.c.parse import make_c_parser
        from pcc.frontends.cpp.inline_functions import references
        found, text = set(), []

        def add(name):
            if name not in found:
                found.add(name)
                used, definition = self.text[name]
                for other in used:
                    add(other)
                text.append(definition)
        for name in sorted(references(unit, self.text), key=list(self.text).index):
            add(name)
        if not text and not self.functions:
            return []
        text = words(RECORDS + (FUNCTIONS if self.functions else ""), self.target_triple) + "".join(text)
        return make_c_parser().parse(text).ext


def records(parser):
    if parser.exception_types is None:
        parser.exception_types = TypeRecords(parser.types.target_triple)
    return parser.exception_types


def record(parser, dtype, coord):
    """The address of the record of a type."""
    return c_ast.UnaryOp("&", c_ast.ID(records(parser).name(parser, dtype), coord), coord)


def runtime_call(parser, name, arguments, coord):
    records(parser).functions = True
    return c_ast.FuncCall(c_ast.ID(name, coord), c_ast.ExprList(arguments, coord), coord)


def _require(parser, coord, what):
    if not available(parser.types.target_triple):
        raise CppDiagnostic("cpp.unsupported.rtti", what + " has no runtime for " + parser.types.target_triple, coord)
    if parser.template_function is not None or parser.instantiating_template or parser.parsing_template or getattr(
            parser, "class_template_method", None) is not None:
        raise CppDiagnostic("cpp.unsupported.rtti", what + " in this template definition is not implemented", coord)


def _polymorphic(dtype):
    dtype = unqualified(dtype)
    return is_class_type(dtype) and dtype.definition is not None and dtype.definition.polymorphic


def parse_dynamic_cast(parser, token):
    """[expr.dynamic.cast]: `dynamic_cast<T>(v)`."""
    coord = token.coord
    parser._expect("<")
    dtype = parser._type(check_lowering=False)
    declaration = parser._type_declarator().parse_abstract()
    dtype = parser._alias_declarator_type(declaration, dtype)
    parser._expect(">")
    parser._expect("(")
    expression = parser._expression()
    parser._expect(")")
    _require(parser, coord, "dynamic_cast")
    if isinstance(dtype, ReferenceType):
        return _cast_reference(parser, dtype, expression, coord)
    target = unqualified(dtype)
    if not isinstance(target, PointerType) or not (
            is_class_type(target.pointee) or unqualified(target.pointee) == "void"):
        raise CppDiagnostic("cpp.invalid-dynamic-cast",
                            "dynamic_cast requires a pointer or reference to a class, or a pointer to void", coord)
    parser._require_value(expression)
    source = unqualified(expression.dtype)
    if not isinstance(source, PointerType) or not is_class_type(source.pointee):
        raise CppDiagnostic("cpp.invalid-dynamic-cast", "the operand is no pointer to a class", coord)
    return _cast(parser, target, expression, coord, "__pcc_cxx_dynamic_cast")


def _cast(parser, target, expression, coord, function):
    """The pointer to `target.pointee` in the object that the pointer `expression` designates."""
    from pcc.frontends.cpp.inheritance import derived_to_base
    from pcc.frontends.cpp.parser import Expression
    source = unqualified(expression.dtype)
    for part in (source.pointee, target.pointee):
        if is_class_type(part):
            require_complete(unqualified(part), coord)
    if const_qualified(source.pointee) and not const_qualified(target.pointee):
        raise CppDiagnostic("cpp.invalid-dynamic-cast", "dynamic_cast cannot cast away constness", coord)
    if unqualified(source.pointee) is unqualified(target.pointee) or derived_to_base(source.pointee, target.pointee):
        return Expression(parser._convert(expression, target, coord), target, constant_fact=not_constant(
            target, "a dynamic_cast", coord))
    if not _polymorphic(source.pointee):
        raise CppDiagnostic("cpp.invalid-dynamic-cast", "the operand has no polymorphic class type", coord)
    wanted = (c_ast.Constant("int", "0", coord) if unqualified(target.pointee) == "void"
              else record(parser, target.pointee, coord))
    node = runtime_call(parser, function, [expression.node, record(parser, source.pointee, coord), wanted], coord)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
    return Expression(c_ast.Cast(typename, node, coord), target, constant_fact=not_constant(
        target, "a dynamic_cast", coord))


def complete_object(parser, expression, coord):
    """The C node of the address of the most derived object that the pointer `expression` designates."""
    _require(parser, coord, "a global delete-expression")
    target = PointerType(ConstType("void") if const_qualified(unqualified(expression.dtype).pointee) else "void")
    node = _cast(parser, target, expression, coord, "__pcc_cxx_dynamic_cast").node
    return c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, PointerType("void"), coord), coord), node, coord)


def _cast_reference(parser, dtype, expression, coord):
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import xvalue
    source = expression.xvalue_object if dtype.rvalue and expression.xvalue_object is not None else expression
    if not is_class_type(dtype.referent) or not is_class_type(source.dtype) or not source.lvalue:
        raise CppDiagnostic("cpp.invalid-dynamic-cast", "dynamic_cast to a reference requires a class object", coord)
    address = parser._unary_expression("&", source, coord)
    pointer = _cast(parser, PointerType(dtype.referent), address, coord, "__pcc_cxx_dynamic_cast_reference")
    result = Expression(c_ast.UnaryOp("*", pointer.node, coord), dtype.referent, True,
                        discarded_known=True, discarded_node=pointer.node, constant_fact=not_constant(unqualified(dtype.referent), "a dynamic_cast", coord))
    return xvalue(result, coord) if dtype.rvalue else result


def parse_typeid(parser, token):
    """[expr.typeid]: `typeid(type-id)` and `typeid(expression)`, lvalues of type const std::type_info."""
    from pcc.frontends.cpp.parser import Expression
    coord = token.coord
    _require(parser, coord, "typeid")
    library = parser.scope.global_scope().names.get("std")
    scope = None if library is None else library.namespace_scope
    info = None if scope is None else scope.names.get("type_info")
    if info is None or not info.dtype.complete:
        raise CppDiagnostic("cpp.missing-typeinfo", "typeid requires the header <typeinfo>", coord)
    node = None
    if parser._sizeof_type_id_ahead():
        parser._expect("(")
        dtype = parser._sizeof_type_id()
    else:
        parser._expect("(")
        start = parser.cursor.position
        parser.unevaluated_depth += 1
        try:
            expression = parser._expression()
        finally:
            parser.unevaluated_depth -= 1
        dtype = expression.dtype
        if _polymorphic(dtype) and (expression.lvalue or expression.xvalue_object is not None):
            parser.cursor.position = start
            expression = parser._expression()
            expression = expression if expression.xvalue_object is None else expression.xvalue_object
            node = runtime_call(parser, "__pcc_cxx_typeid",
                                [parser._unary_expression("&", expression, coord).node], coord)
    parser._expect(")")
    dtype = unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype)
    if is_class_type(dtype):
        require_complete(dtype, coord)
    result = ConstType(info.dtype)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, PointerType(result), coord), coord)
    if node is None:
        # [expr.typeid]/1: a statically selected type_info object has
        # static storage. Publish one address per record for constexpr
        # pointer initializers, without modeling its bytes as constants.
        from pcc.frontends.cpp.sema import Symbol
        table = records(parser)
        name = table.name(parser, dtype)
        if name not in table.published:
            parser.lowered.publish(Symbol(name, "value", coord, dtype=result, c_name=name), None)
            table.published.add(name)
        address = c_ast.UnaryOp("&", c_ast.ID(name, coord), coord)
    else:
        address = node
    address = c_ast.Cast(typename, address, coord)
    return Expression(c_ast.UnaryOp("*", address, coord), result, True, discarded_known=True, discarded_node=node,
                      constant_fact=not_constant(info.dtype, "a typeid expression", coord))
