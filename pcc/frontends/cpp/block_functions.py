"""Function declarations in a block ([basic.link]/6, [basic.scope.hiding]).

`void f(int);` in a function body declares the function `f` of the innermost
enclosing namespace. The block binds the name, which hides `f` of every outer
scope and turns off argument-dependent lookup ([basic.lookup.argdep]/3). The
namespace itself does not show the name, but a later declaration there
redeclares the same function.

Functions that return a class by value and declarations that name a type of the
block or of an enclosing class are diagnosed.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.declarators import groups_function
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol, next_declaration_serial
from pcc.frontends.cpp.templates import same_signature


def _name_ahead(parser):
    """The index of the name in `[extern] type name (` at the cursor, or None."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    index = start
    while tokens[index].kind == "ID" or tokens[index].value in ("*", "&", ":", "::") or (
            tokens[index].value.isalpha() and tokens[index].value not in ("return", "new", "delete", "operator")):
        index += 1
    if index > start and groups_function(tokens, index):
        while tokens[index].kind != "ID" or tokens[index + 1].value != "(":
            index += 1
        return index
    name = tokens[index - 1]
    if tokens[index].value != "(" or name.kind != "ID" or index - start < 2 or tokens[index - 2].value in (":", "::"):
        return None
    return index - 1


def ahead(parser):
    from pcc.frontends.cpp.constructors import _function_declaration_ahead
    name = _name_ahead(parser)
    if parser.parsing_template or parser.template_function is not None or name is None:
        return False
    with parser.cursor.tentative():
        try:
            parser._accept("extern")
            if not parser._is_type(parser._peek()):
                return False
            dtype = parser._abstract_pointer_type(parser._type(check_lowering=False))
            if is_class_type(dtype) or not groups_function(parser.cursor.tokens, parser.cursor.position) and parser._peek().kind != "ID":
                return False
            parser.cursor.position = name + 1
            parser._expect("(")
            return _function_declaration_ahead(parser)
        except CppDiagnostic:
            return False


def _check_tokens(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value != ";" and tokens[index].kind != "EOF":
        if tokens[index].value == "(":  # A default argument can hold a list or a lambda-expression.
            from pcc.frontends.cpp.parameter_packs import balanced_end
            index = balanced_end(tokens, index)
            continue
        if tokens[index].value == "{":
            raise CppDiagnostic("cpp.invalid-function-definition",
                                "a function definition is not allowed in a block", tokens[index].coord)
        scope = parser.scope
        while tokens[index].kind == "ID" and scope.kind != "namespace":
            found = scope.names.get(tokens[index].value)
            if found is not None and found.kind != "function" and found.kind != "value":
                raise CppDiagnostic("cpp.unsupported.block-function-declarations",
                                    "a block function declaration that names a local type is not implemented",
                                    tokens[index].coord)
            scope = scope.parent
        index += 1


def declare(parser):
    block, namespace = parser.scope, parser.scope.namespace()
    name = parser.cursor.tokens[_name_ahead(parser)]
    _check_tokens(parser)
    before = namespace.names.get(name.value)
    known = [] if before is None or before.kind != "function" else list(before.overloads)
    parser.scope = namespace
    try:
        declaration = parser._function()
    finally:
        parser.scope = block
    group = namespace.names[name.value]
    symbol = next(item for item in group.overloads if item.c_name == declaration.name)
    if symbol not in known:
        hide(namespace, symbol)
    parser.class_template_declarations.append(declaration)
    bound = block.names.get(name.value)
    if bound is None:
        bound = Symbol(name.value, "function", name.coord)
        bound.block_declared = True
        block.names[name.value] = bound
    elif not getattr(bound, "block_declared", False):
        raise CppDiagnostic("cpp.redeclaration", "'" + name.value + "' is already declared in this block", name.coord)
    if symbol not in bound.overloads:
        bound.overloads.append(symbol)
    return c_ast.EmptyStatement(name.coord)


def hide(namespace, symbol):
    """Take a function that the namespace itself does not declare out of its names."""
    group = namespace.names[symbol.name]
    group.overloads.remove(symbol)
    if not group.overloads:
        del namespace.names[symbol.name]
    if symbol not in namespace.hidden_functions:
        namespace.hidden_functions.append(symbol)


def redeclares(symbol, previous):
    """Whether two declarations with one name in one namespace are of one function ([over.dcl])."""
    if symbol.template_parameters and previous.template_parameters:
        return same_signature(symbol, previous)
    return (not symbol.template_parameters and not previous.template_parameters
            and symbol.parameters == previous.parameters and symbol.variadic == previous.variadic)


def redeclare(scope, symbol):
    """Show a function that a block or a friend declaration has declared, now that the namespace declares it."""
    for hidden in scope.hidden_functions:
        if hidden.name == symbol.name and redeclares(symbol, hidden):
            scope.hidden_functions.remove(hidden)
            hidden.serial = next_declaration_serial()
            group = scope.names.get(symbol.name)
            if group is None:
                group = scope.names[symbol.name] = Symbol(symbol.name, "function", hidden.coord)
            if group.kind == "function":
                group.overloads.append(hidden)
            return
