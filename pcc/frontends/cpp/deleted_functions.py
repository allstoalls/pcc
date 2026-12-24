"""Deleted definitions of functions that are not templates ([dcl.fct.def.delete]).

`= delete;` declares a function and defines it as deleted. It takes part in
overload resolution like any other function. Selecting it makes the program
ill-formed, also in an unevaluated operand, and nothing is emitted for it. A
deleted special member is declared by the user, so it suppresses implicit
declarations as any other would, and it is not user-provided
([dcl.fct.def.default]/5).
"""

from pcc.frontends.cpp.diagnostics import CppDiagnostic


def ahead(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    return tokens[index].value == "=" and tokens[index + 1].value == "delete"


def declaration_ahead(parser):
    """Whether the declaration at the cursor ends with `= delete;` or `= default;`.

    Its parameters name types only: no body here uses them.
    """
    tokens, index, depth = parser.cursor.tokens, parser.cursor.position, 0
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value in ("(", "["):
            depth += 1
        elif value in (")", "]"):
            depth -= 1
        elif not depth and value in (";", "{"):
            return (value == ";" and tokens[index - 1].value in ("delete", "default")
                    and tokens[index - 2].value == "=")
        index += 1
    return False


def finish(parser, symbol, coord, *, redeclaration=False):
    """Consume the `= delete;` that ends this declaration of `symbol`."""
    if redeclaration:
        # [dcl.fct.def.delete]/4
        raise CppDiagnostic("cpp.deleted-definition-not-first",
                            "a deleted definition must be the first declaration", coord)
    parser._expect("=")
    parser._expect("delete")
    parser._expect(";")
    symbol.deleted = symbol.defined = True


def deleted(symbol):
    """Whether this function, or the template that it specializes, is defined as deleted."""
    origin = None if getattr(symbol, "explicitly_specialized", False) else getattr(symbol, "template_origin", None)
    return getattr(symbol, "deleted", False) or origin is not None and origin.deleted_template


def require_usable(symbol, coord):
    """[dcl.fct.def.delete]/2."""
    if deleted(symbol):
        raise CppDiagnostic("cpp.use-of-deleted-function", "use of deleted function '" + symbol.name + "'", coord)


def declares_default_constructor(definition):
    """Whether the class declares a constructor that needs no argument as deleted."""
    return any(deleted(constructor) and all(
        default is not None for default in getattr(constructor, "default_arguments", None)
        or (None,) * len(constructor.parameters)) for constructor in definition.constructors.overloads)
