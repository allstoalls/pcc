"""Copy and move members that a class defaults in its own definition.

N4659 [class.copy.ctor], [class.copy.assign], [dcl.fct.def.default]. A copy
that is defaulted on its first declaration is trivial under the same condition
as an implicit one, so class_values copies the object and no function exists.
The declaration is recorded, because it suppresses others: a declared move
deletes an implicit copy, and any declared constructor suppresses the implicit
default constructor.

The class must be one that class_values copies. A declaration that would need
a function of its own, or that is not public, is an explicit gap.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, ReferenceType, unqualified

COPY_CONSTRUCTOR, MOVE_CONSTRUCTOR = "copy constructor", "move constructor"
COPY_ASSIGNMENT, MOVE_ASSIGNMENT = "copy assignment", "move assignment"


def unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.class-initialization", message, coord)


def ahead(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    return tokens[index].value == "=" and tokens[index + 1].value == "default"


def _operand(owner, parameters):
    """"copy" for `(const T &)`, "move" for `(T &&)`, otherwise None."""
    if len(parameters) != 1 or not isinstance(parameters[0], ReferenceType):
        return None
    reference = parameters[0]
    if unqualified(reference.referent) is not owner:
        return None
    if reference.rvalue:
        return None if isinstance(reference.referent, ConstType) else "move"
    return "copy" if isinstance(reference.referent, ConstType) else None


def constructor(definition, parameters, coord, *, explicit, defaults):
    """Record `T(const T &) = default` or `T(T &&) = default`, if it is one."""
    operand = _operand(definition.dtype, parameters)
    if operand is None or any(defaults):
        return False
    if explicit:
        unsupported("an explicit defaulted copy constructor is not implemented", coord)
    _record(definition, COPY_CONSTRUCTOR if operand == "copy" else MOVE_CONSTRUCTOR, coord)
    return True


def assignment(parser, definition, result, parameters, coord, *, plain):
    """Consume `= default;` of a member `operator=`."""
    operand = _operand(definition.dtype, parameters)
    if operand is None or not plain or result != ReferenceType(definition.dtype):
        unsupported("only `T &operator=(const T &)` and `T &operator=(T &&)` can be defaulted here", coord)
    parser._expect("=")
    parser._expect("default")
    parser._expect(";")
    _record(definition, COPY_ASSIGNMENT if operand == "copy" else MOVE_ASSIGNMENT, coord)


def _record(definition, name, coord):
    if name in definition.defaulted_copies:
        raise CppDiagnostic("cpp.redeclaration", "a " + name + " cannot be redeclared in its class", coord)
    if definition.access != "public":
        unsupported("a defaulted " + name + " that is not public is not implemented", coord)
    definition.defaulted_copies[name] = coord


def copy_constructor_deleted(definition):
    """[class.copy.ctor]/6: a declared move deletes the implicit copy constructor."""
    declared = definition.defaulted_copies
    return COPY_CONSTRUCTOR not in declared and (MOVE_ASSIGNMENT in declared or _declares_move_constructor(definition))


def copy_assignment_deleted(definition):
    """[class.copy.assign]/4: a declared move deletes the implicit copy assignment."""
    declared = definition.defaulted_copies
    return COPY_ASSIGNMENT not in declared and (MOVE_ASSIGNMENT in declared or _declares_move_constructor(definition))


def _declares_move_constructor(definition):
    """[class.copy.ctor]/2, including one that is defined as deleted."""
    from pcc.frontends.cpp.constructors import is_copy_constructor
    return MOVE_CONSTRUCTOR in definition.defaulted_copies or any(
        is_copy_constructor(candidate, definition.dtype) and candidate.parameters[0].rvalue
        for candidate in definition.constructors.overloads)


def check_completed(definition):
    """Require trivial copies, and a default constructor that was declared."""
    if not definition.defaulted_copies:
        return
    from pcc.frontends.cpp.class_values import trivially_copied
    coord = next(iter(definition.defaulted_copies.values()))
    if not trivially_copied(definition.dtype):
        unsupported("a defaulted copy or move of this class requires its own definition", coord)
    if not definition.constructors.overloads and any(
            name in definition.defaulted_copies for name in (COPY_CONSTRUCTOR, MOVE_CONSTRUCTOR)):
        unsupported("a class whose only constructors are defaulted copies is not implemented", coord)
