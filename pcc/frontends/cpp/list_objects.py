"""Objects of type std::initializer_list that a braced list initializes: `std::initializer_list<E> x = {...}`.

N4659 [dcl.init.list]/5,6. The list refers to an array of its elements, which
lives as long as the object x, because x holds it as a reference would hold a
temporary object. So the declaration of x also declares the array. A block
object has an array in the same block, and an object with static storage
duration has a static one, whose elements are constants or are constructed
where x would be.

The array of a list that is an argument or a part of an expression is a
temporary object (braced_lists.py). Explicit gaps: a reference to a list, a
thread_local list, and constant expressions that read the elements.
"""
from contextlib import contextmanager

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.braced_lists import copies, list_element, stores
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import parse_initializer_list
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import ArrayType, PointerType, unqualified


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.braced-lists", message, coord)


def _opening(parser):
    """The index of the `{` of the initializer ahead, or None."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    index += tokens[index].value == "="
    return index if tokens[index].value == "{" and tokens[index + 1].value != "}" else None


def ahead(parser, dtype):
    """Whether an object of this type is a list and gets its elements from the initializer ahead."""
    return parser.template_function is None and list_element(dtype) is not None and _opening(parser) is not None


def _fields(dtype, name, count, coord):
    """The C initializer of the list object: the first element and the number of them."""
    members = unqualified(dtype).definition.members
    if len(members) != 2 or not isinstance(unqualified(members[0].dtype), PointerType):
        _unsupported(coord, "this std::initializer_list does not hold a pointer and a size")
    return c_ast.InitList([c_ast.ID(name, coord), c_ast.Constant("int", str(count), coord)], coord)


def _complete(dtype, coord):
    from pcc.frontends.cpp.classes import require_complete
    require_complete(dtype, coord)


def declare_local(parser, symbol):
    """The statements of a block object whose list is ahead."""
    from pcc.frontends.cpp.class_arrays import initialize
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.class_values import copy_initialize, trivially_copied
    coord, dtype, stored = symbol.coord, symbol.dtype, unqualified(list_element(symbol.dtype))
    _complete(dtype, coord)
    if is_class_type(stored):
        _complete(stored, coord)
    equals, start = parser._accept("="), parser._peek()
    initializer = parse_initializer_list(parser)
    if copies(initializer.clauses, unqualified(dtype)):
        return parser._copied_object(symbol, copy_initialize(parser, symbol, initializer.clauses[0], start, equals))
    parser._end_init_declarator()
    count, name = len(initializer.clauses), parser._fresh_projection_name("__pcc_cpp_list_")
    array = Symbol("<list>", "value", coord, dtype=ArrayType(stored, count), c_name=name)
    constructed = is_class_type(stored) and not trivially_copied(stored)
    elements = (initialize(parser, array.dtype, c_ast.ID(name, coord), "list", initializer, coord) if constructed
                else stores(parser, name, stored, initializer.clauses, coord))
    statements = [parser._decl(name, array.dtype, coord),
                  end_statement(parser, c_ast.Compound(elements, coord), coord)]
    if constructed:
        parser.lifetimes.register(parser, array)
    symbol.initialization_complete, symbol.jump_entry = True, "initialized"
    return [*statements, parser._decl(symbol.c_name, dtype, coord, _fields(dtype, name, count, coord))]


def _copied_list(parser, dtype, opening):
    """Whether the only clause of the list at the index `opening` is another object of the type `dtype`."""
    cursor, tokens = parser.cursor, parser.cursor.tokens
    if tokens[opening + 1].value == "{":
        return False
    position, halved = cursor.position, cursor.halved
    cursor.position = opening
    parser.unevaluated_depth += 1
    try:
        return copies(parse_initializer_list(parser).clauses, unqualified(dtype))
    finally:
        parser.unevaluated_depth -= 1
        cursor.position, cursor.halved = position, halved


def static_object(parser, symbol, dtype, *, constant=False):
    """Whether the list ahead initializes `symbol`, with static storage duration, and its C initializer.

    The initializer is None if code stores the value before main. The end of
    the declaration stays ahead.
    """
    from pcc.frontends.cpp.class_arrays import static_construction
    from pcc.frontends.cpp.dynamic_initialization import _store
    from pcc.frontends.cpp.objects import check_static_array, construct_static, define
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    coord = symbol.coord
    if not ahead(parser, dtype) or _copied_list(parser, dtype, _opening(parser)):
        return False, None
    if getattr(symbol, "thread_local", False):
        _unsupported(coord, "a thread_local std::initializer_list is not implemented")
    _complete(dtype, coord)
    opening, end = _opening(parser), _end(parser)
    tokens = tuple(parser.cursor.tokens[opening:end])
    array = Symbol("<list>", "value", coord, dtype=ArrayType(unqualified(list_element(dtype)), None),
                   c_name=parser._fresh_projection_name("__pcc_cpp_list_"))
    array.internal_linkage = True
    before = len(parser.dynamic_initializers)
    enclosing, constinit = parser.cursor, parser.constinit
    parser.cursor, parser.constinit = TokenCursor(tokens + (CppToken(";", ";", coord), CppToken("EOF", "", coord))), None
    try:
        if static_construction(array.dtype, coord):
            initializer = construct_static(parser, array, array.dtype)
        else:
            check_static_array(parser, array.dtype, True, coord)
            initializer, array.dtype, _ = define(parser, array.c_name, array.dtype, True, constant, coord)
    finally:
        parser.cursor, parser.constinit = enclosing, constinit
    parser.cursor.position = end
    if constant and len(parser.dynamic_initializers) != before:
        _unsupported(coord, "a constexpr std::initializer_list of elements that code constructs is not implemented")
    _place(parser, array, initializer, coord)
    fields = _fields(dtype, array.c_name, array.dtype.bound, coord)
    if len(parser.dynamic_initializers) == before:
        return True, fields
    # The unit that constructs the elements of an inline variable also decides which array it refers to.
    _store(parser, c_ast.ID(symbol.c_name, coord), dtype, fields, coord, parser.dynamic_initializers)
    return True, None


def _end(parser):
    """The index after the closing brace of the list ahead."""
    tokens, index, depth = parser.cursor.tokens, _opening(parser), 0
    while True:
        value = tokens[index].value
        if tokens[index].kind == "EOF":
            raise CppDiagnostic("cpp.invalid-initializer-list", "unterminated initializer list", tokens[index].coord)
        depth += (value in ("{", "(", "[")) - (value in ("}", ")", "]"))
        index += 1
        if not depth:
            return index


def _place(parser, array, initializer, coord):
    """Define the static array at namespace scope, before the objects that can name it."""
    from pcc.frontends.cpp.objects import mutable
    dtype = array.dtype if initializer is not None else mutable(array.dtype)
    announced = parser._decl(array.c_name, dtype, coord)
    definition = parser._decl(array.c_name, dtype, coord,
                              c_ast.InitList([], coord) if initializer is None else initializer)
    announced.storage, definition.storage = ["static"], ["static"]
    parser.static_storage.append(announced)
    parser.inline_constant_objects.append(definition)
    parser.function_projection_names.add(array.c_name)


def block_static(parser, owner, dtype, keyword, *, for_init, constexpr, thread):
    """`static std::initializer_list<E> x = {...};` as `static E elements[] = {...};` and a constant x, or None.

    The array has a name that follows from x, so all units that define `owner` share both.
    """
    from pcc.frontends.cpp.local_static_objects import _define_storage, shared_name
    from pcc.frontends.cpp.local_statics import declare
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    cursor = parser.cursor
    if list_element(dtype) is None or parser._peek().kind != "ID":
        return None
    position, name = cursor.position, cursor.take()
    if not ahead(parser, dtype) or _copied_list(parser, dtype, _opening(parser)):
        cursor.position = position
        return None
    coord, end = name.coord, _end(parser)
    if thread:
        _unsupported(coord, "a thread_local std::initializer_list is not implemented")
    if cursor.tokens[end].value != ";":
        code = "cpp.unsupported.for-declaration-list" if for_init else "cpp.unsupported.init-declarator-list"
        raise CppDiagnostic(code, "multiple static init-declarators are not implemented", cursor.tokens[end].coord)
    _complete(dtype, coord)
    element, array = "__pcc_element_" + name.value, "__pcc_elements_" + name.value
    parser.scope.names[element] = Symbol(element, "type", coord, dtype=unqualified(list_element(dtype)))
    tokens = [CppToken(keyword.kind, "static", coord), CppToken("ID", element, coord), CppToken("ID", array, coord),
              *(CppToken(sign, sign, coord) for sign in "[]="), *cursor.tokens[_opening(parser):end],
              CppToken(";", ";", coord), CppToken("EOF", "", coord)]
    parser.cursor = TokenCursor(tokens)
    try:
        statement = declare(parser, constexpr=constexpr)
    finally:
        parser.cursor = cursor
    cursor.position = end + 1
    elements = parser.scope.names[array]
    symbol = parser.scope.declare(Symbol(name.value, "value", coord, dtype=dtype))
    shared = getattr(owner, "definition_linkage", None) == "external_odr"
    symbol.c_name = ("_Z" + shared_name(owner, name.value) if shared
                     else parser._fresh_projection_name("__pcc_cpp_static_"))
    symbol.initialization_complete, symbol.jump_entry = True, "static"
    parser.function_projection_names.add(symbol.c_name)
    _define_storage(parser, symbol.c_name, dtype, shared, coord,
                    _fields(dtype, elements.c_name, elements.dtype.bound, coord))
    return statement


def holds_temporaries(owner):
    """Whether a list can give an object of this aggregate class a list whose elements have to be destroyed."""
    from pcc.frontends.cpp.arrays import element_type
    from pcc.frontends.cpp.class_values import trivially_copied
    for symbol in owner.definition.elements:
        dtype = unqualified(element_type(symbol.dtype))
        stored = list_element(dtype)
        if stored is not None and is_class_type(unqualified(stored)) and not trivially_copied(unqualified(stored)) or (
                stored is None and is_class_type(dtype) and dtype.definition is not None and dtype.definition.aggregate
                and holds_temporaries(dtype)):
            return True
    return False


@contextmanager
def owned(parser, *, by_declaration=True):
    """Whether a declared object owns the arrays of the lists that initialize its members ([class.temporary]/6)."""
    previous = parser.list_owner
    frame = parser.lifetimes.frames[-1] if by_declaration and parser.lifetimes.frames else None
    parser.list_owner = frame
    try:
        yield
    finally:
        parser.list_owner = previous


def member(parser, dtype, field, initializer, coord):
    """The statements that initialize the list `field` of a declared aggregate, whose arrays live as long as it."""
    from pcc.frontends.cpp.class_arrays import initialize
    from pcc.frontends.cpp.class_values import trivially_copied
    stored = unqualified(list_element(dtype))
    _complete(dtype, coord)
    array = Symbol("<list>", "value", coord, dtype=ArrayType(stored, len(initializer.clauses)),
                   c_name=parser._fresh_projection_name("__pcc_cpp_list_"))
    if parser.list_owner is parser.static_frame:
        _place(parser, array, None, coord)
    else:
        parser.temporary_storage.append(parser._decl(array.c_name, array.dtype, coord))
    place = c_ast.ID(array.c_name, coord)
    if is_class_type(stored) and not trivially_copied(stored):
        statements = initialize(parser, array.dtype, place, "list", initializer, coord)
        parser.lifetimes.register(parser, array)
    else:
        statements = stores(parser, array.c_name, stored, initializer.clauses, coord)
    fields = _fields(dtype, array.c_name, len(initializer.clauses), coord)
    names = [member.c_name or member.name for member in unqualified(dtype).definition.members]
    return [*statements, *(c_ast.Assignment("=", c_ast.StructRef(field, ".", c_ast.ID(name, coord), coord), value, coord)
                           for name, value in zip(names, fields.exprs))]
