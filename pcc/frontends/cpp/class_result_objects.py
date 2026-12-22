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
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, array_type, unqualified


class ResultObject:
    """The candidate of the function body at the cursor."""

    def __init__(self, parser, result_type):
        self.name = _returned_name(parser)
        self.scope = parser.scope
        self.result_type = unqualified(result_type)
        self.symbol = None

    def declared(self, parser, symbol):
        """Give the object a name of its own, which `place` replaces later."""
        if (self.name is None or self.symbol is not None or symbol.name != self.name
                or parser.scope is not self.scope or unqualified(symbol.dtype) is not self.result_type):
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


def _names_local_object(expression):
    """Whether this id-expression names an automatic object, which `return` can move."""
    symbol = expression.symbol
    return (expression.lvalue and symbol is not None and symbol.kind == "value"
            and not isinstance(symbol.dtype, ReferenceType) and not getattr(symbol, "namespace_object", False)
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
    if _names_local_object(expression) and any(
            candidate.parameters and isinstance(candidate.parameters[0], ReferenceType)
            and candidate.parameters[0].rvalue for candidate in candidates.overloads):
        try:
            selected = select(False)
        except CppDiagnostic:
            selected = None
        if selected is not None and isinstance(selected.parameters[0], ReferenceType) and selected.parameters[0].rvalue:
            return selected, xvalue(expression, coord)
    return select(True), expression


def require_copy(parser, expression, coord, *, emitted=True):
    """The constructor that copies or moves this object, and its operand.

    The constructor is None for an implicit copy. An `emitted` one is a C
    structure assignment, so every member must have a trivial copy. The class
    itself can have a destructor.
    """
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.constructor_lists import converting_candidates
    from pcc.frontends.cpp.constructors import is_copy_constructor
    from pcc.frontends.cpp.default_constructors import require_usable
    dtype = unqualified(expression.dtype)
    definition = dtype.definition
    if any(is_copy_constructor(candidate, dtype) for candidate in definition.constructors.overloads):
        candidates = converting_candidates(definition.constructors)
        selected, expression = _selected_copy(parser, candidates, expression, coord)
        if not is_copy_constructor(selected, dtype):
            raise CppDiagnostic("cpp.unsupported.class-result-prvalue",
                                "selected non-copy conversion needs a separate result owner", coord)
        parser.scope.check_member_access(selected, coord)
        require_usable(selected, coord, object_type=dtype)
        return selected, expression
    if _implicit_copy_deleted(definition, coord):
        raise CppDiagnostic("cpp.deleted-function",
                            "the implicit copy constructor of '" + dtype.name + "' is deleted", coord)
    if emitted and (definition.base is not None or definition.polymorphic or not all(
            _copied_with_its_class(member.dtype, trivially_copied) for member in definition.members)):
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "the implicit copy constructor of '" + dtype.name + "' needs a definition", coord)
    return None, expression


def _implicit_copy_deleted(definition, coord):
    """[class.copy.ctor]/6,10: a declared move or a member that cannot be copied deletes it."""
    from pcc.frontends.cpp.class_result_abi import class_parts
    from pcc.frontends.cpp.class_values import declares_move_assignment
    from pcc.frontends.cpp.constructors import is_copy_constructor
    from pcc.frontends.cpp.defaulted_copies import copy_constructor_deleted
    if declares_move_assignment(definition) or copy_constructor_deleted(definition):
        return True
    for part in class_parts(definition):
        copies = [candidate for candidate in part.definition.constructors.overloads
                  if is_copy_constructor(candidate, part)]
        if not copies and _implicit_copy_deleted(part.definition, coord) or copies and all(
                getattr(candidate, "constructor_deleted", False) for candidate in copies):
            return True
        if any(getattr(candidate, "access", "public") != "public" for candidate in copies):
            raise CppDiagnostic("cpp.unsupported.class-initialization",
                                "access to the copy constructor of a member class is not checked", coord)
    return False


def _copied_with_its_class(dtype, trivially_copied):
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    return not is_class_type(dtype) or trivially_copied(dtype)


def place(body, symbol, hidden):
    """Replace the object's declaration and uses by the storage at `hidden`."""
    pending = [body]
    while pending:
        node = pending.pop()
        for field in node.__slots__:
            if field in ("coord", "__weakref__"):
                continue
            value = getattr(node, field)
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
