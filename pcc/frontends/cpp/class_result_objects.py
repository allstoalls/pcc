"""The named object that a function constructs in its caller's result storage.

N4659 [class.copy.elision]/1.1, [stmt.return]. When every `return` of a body
names one local object of the result type, which the outermost block declares,
that object is the result: its constructor runs on the caller's storage, no
copy is made, and this function does not destroy it. A usable copy constructor
is still required.

Any other object is copied into the result storage before the local objects
are destroyed. [class.copy.elision]/3: a local object that the statement names
is moved, when overload resolution selects a constructor that takes `T &&`.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, unqualified


class ResultObject:
    """The candidate of the function body at the cursor."""

    def __init__(self, parser, result_type):
        self.name = _returned_name(parser)
        self.scope = parser.scope
        self.result_type = unqualified(result_type)  # None while the return statements still have to give it.
        self.symbol = None

    def declared(self, parser, symbol):
        """Give the object a name of its own, which `place` replaces later."""
        if (self.name is None or self.symbol is not None or symbol.name != self.name
                or parser.scope is not self.scope):
            return
        dtype = unqualified(symbol.dtype)
        if self.result_type is None:
            from pcc.frontends.cpp.class_result_abi import in_memory
            if not in_memory(dtype, symbol.coord):
                return
        elif dtype is not self.result_type:
            return
        symbol.c_name = parser._fresh_projection_name("__pcc_cpp_result_object_")
        symbol.result_object = True
        self.symbol = symbol

    def named_by(self, expression):
        return (self.symbol is not None and isinstance(expression.node, c_ast.ID)
                and expression.node.name == self.symbol.c_name)


def _returned_name(parser):
    """The identifier of every `return x;` up to the end of the body, or None."""
    tokens, position = parser.cursor.tokens, parser.cursor.position
    found, depth = None, 0
    while True:
        token = tokens[position]
        if token.kind == "EOF":
            return None
        if token.value == "{":
            depth += 1
        elif token.value == "}":
            depth -= 1
            if not depth:
                return found
        elif token.value == "return":
            name = tokens[position + 1]
            if name.kind != "ID" or tokens[position + 2].value != ";" or found not in (None, name.value):
                return None
            found = name.value
        position += 1


def declared(parser, symbol):
    owner = getattr(parser, "class_result_object", None)
    if owner is not None:
        owner.declared(parser, symbol)


def _names_local_object(parser, expression):
    """Whether this id-expression names an automatic object, which `return` can move.

    C++20 [class.copy.elision]/3 also moves from the object of an rvalue reference.
    """
    symbol = expression.symbol
    return (expression.lvalue and symbol is not None and symbol.kind == "value"
            and (not isinstance(symbol.dtype, ReferenceType) or parser.cpp20 and symbol.dtype.rvalue)
            and not getattr(symbol, "namespace_object", False)
            and getattr(symbol, "class_owner", None) is None and getattr(symbol, "jump_entry", None) != "static")


def _selected_copy(parser, candidates, expression, coord):
    """The selected constructor, and the operand with its value category."""
    from pcc.frontends.cpp.references import xvalue
    from pcc.frontends.cpp.sema import resolve_overload

    def select(lvalue):
        return resolve_overload(candidates, [expression.dtype], parser.types, coord,
                                [expression.null_pointer], [lvalue])

    if expression.xvalue_object is not None:
        return select(False), expression
    if _names_local_object(parser, expression) and any(
            candidate.parameters and isinstance(candidate.parameters[0], ReferenceType)
            and candidate.parameters[0].rvalue for candidate in candidates.overloads):
        try:
            selected = select(False)
        except CppDiagnostic:
            selected = None
        if selected is not None and isinstance(selected.parameters[0], ReferenceType) and selected.parameters[0].rvalue:
            return selected, xvalue(expression, coord)
    return select(True), expression


def as_rvalue(parser, expression, dtype, coord):
    """The operand of a `return` that converts to the class `dtype`.

    A local object is an rvalue if a constructor then takes it by rvalue reference.
    """
    from pcc.frontends.cpp.implicit_members import copy_candidates
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.constructor_lists import converting_candidates
    from pcc.frontends.cpp.references import xvalue
    from pcc.frontends.cpp.sema import resolve_overload
    if not _names_local_object(parser, expression) or isinstance(expression.symbol.dtype, ReferenceType) or (
            not is_class_type(dtype) or not is_class_type(expression.dtype)):
        return expression
    group = copy_candidates(parser, dtype) if unqualified(dtype) is unqualified(expression.dtype) else (
        unqualified(dtype).definition.constructors)
    if group is None:
        return expression  # The copy is a C structure copy.
    try:
        selected = resolve_overload(converting_candidates(group),
                                    [expression.dtype], parser.types, coord, [False], [False])
    except CppDiagnostic:
        return expression
    first = selected.parameters[0] if selected.parameters else None
    return xvalue(expression, coord) if isinstance(first, ReferenceType) and first.rvalue else expression


def require_copy(parser, expression, coord):
    """The constructor that copies or moves this object, and its operand.

    The constructor is None for an implicit copy that is a C structure copy.
    """
    from pcc.frontends.cpp.constructor_lists import converting_candidates
    from pcc.frontends.cpp.constructors import is_copy_constructor
    from pcc.frontends.cpp.default_constructors import require_usable
    from pcc.frontends.cpp.implicit_members import copying_constructors
    dtype = unqualified(expression.dtype)
    candidates = copying_constructors(parser, dtype, expression, coord)
    if candidates is None:
        return None, expression
    selected, expression = _selected_copy(parser, converting_candidates(candidates), expression, coord)
    if not is_copy_constructor(selected, dtype):
        raise CppDiagnostic("cpp.unsupported.class-result-prvalue",
                            "selected non-copy conversion needs a separate result owner", coord)
    parser.scope.check_member_access(selected, coord)
    require_usable(selected, coord, object_type=dtype)
    return selected, expression


def place(body, symbol, hidden):
    """Replace the object's declaration and uses by the storage at `hidden`."""
    pending = [body]
    while pending:
        node = pending.pop()
        for field in node.__slots__:
            if field in ("coord", "__weakref__"):
                continue
            value = getattr(node, field, None)  # Some nodes leave a slot unset.
            if isinstance(value, list):
                _place_items(value, symbol, hidden)
                pending.extend(item for item in value if isinstance(item, c_ast.Node))
            elif _names(value, symbol):
                setattr(node, field, _object(value, hidden))
            elif isinstance(value, c_ast.Node):
                pending.append(value)


def _place_items(items, symbol, hidden):
    kept = []
    for item in items:
        if _names(item, symbol):
            kept.append(_object(item, hidden))
        elif isinstance(item, c_ast.Decl) and item.name == symbol.c_name:
            if item.init is not None:
                kept.append(_initialized(item, hidden))
        else:
            kept.append(item)
    items[:] = kept


def _names(node, symbol):
    return isinstance(node, c_ast.ID) and node.name == symbol.c_name


def _object(node, hidden):
    return c_ast.UnaryOp("*", c_ast.ID(hidden, node.coord), node.coord)


def _initialized(declaration, hidden):
    """An aggregate's initializer becomes the value that is stored at `hidden`."""
    coord, value = declaration.coord, declaration.init
    if isinstance(value, c_ast.InitList):
        declared = declaration.type
        unnamed = c_ast.TypeDecl(None, [], declared.type, coord)
        value = c_ast.CompoundLiteral(c_ast.Typename(None, [], unnamed, coord), value, coord)
    return c_ast.Assignment("=", _object(declaration, hidden), value, coord)
