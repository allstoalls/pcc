"""Copy and move members that a class defaults in its own definition.

N4659 [class.copy.ctor], [class.copy.assign], [dcl.fct.def.default]. A copy
that is defaulted on its first declaration is what an implicit one would be:
a structure copy, or a function that implicit_members makes. The declaration
is recorded, because it suppresses others: a declared move deletes an implicit
copy, and any declared constructor suppresses the implicit default constructor.

One that is not public is always a function of implicit_members, so that each use checks its access.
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


def empty_body(parser):
    """Read the `= default;` ahead as `{};`.

    A default constructor or a destructor that is defaulted after its class is
    user-provided ([dcl.fct.def.default]/5), so an empty body means the same.
    """
    cursor = parser.cursor
    start = cursor.position
    if cursor.tokens[start + 2].value != ";":
        raise CppDiagnostic("cpp.expected-token", "expected ';' after '= default'", cursor.tokens[start + 2].coord)
    if not isinstance(cursor.tokens, list):
        cursor.tokens = list(cursor.tokens)
    cursor.tokens[start:start + 2] = [type(token)("CPP_OPERATOR", value, token.coord) for token, value in zip(
        cursor.tokens[start:start + 2], "{}")]


def require_copy(parser, owner, parameters, coord):
    """Whether a function that is defaulted after its class copies or moves an object of it."""
    if _operand(owner, parameters) is None:
        raise CppDiagnostic("cpp.invalid-defaulted-constructor", "only a special member function can be defaulted", coord)
    if parser.kept_definition is not None:
        unsupported("a copy of a class template that is defaulted after the class is not implemented", coord)
    return True


def assignment_ahead(parser, owner, result, parameters, coord):
    """Whether `= default;` ends the definition of `owner::operator=`. It then reads as an empty body."""
    if not ahead(parser):
        return False
    if result != ReferenceType(owner):
        raise CppDiagnostic("cpp.invalid-defaulted-assignment", "a defaulted assignment returns `T &`", coord)
    require_copy(parser, owner, parameters, coord)
    empty_body(parser)
    return True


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


def constructor(definition, parameters, coord, *, explicit, defaults, nonthrowing):
    """Record `T(const T &) = default` or `T(T &&) = default`, if it is one."""
    operand = _operand(definition.dtype, parameters)
    if operand is None or any(defaults):
        return False
    if explicit:
        unsupported("an explicit defaulted copy constructor is not implemented", coord)
    _record(definition, COPY_CONSTRUCTOR if operand == "copy" else MOVE_CONSTRUCTOR, coord, nonthrowing)
    return True


def assignment(parser, definition, result, parameters, coord, *, plain, nonthrowing):
    """Consume `= default;` of a member `operator=`."""
    operand = _operand(definition.dtype, parameters)
    if operand is None or not plain or result != ReferenceType(definition.dtype):
        unsupported("only `T &operator=(const T &)` and `T &operator=(T &&)` can be defaulted here", coord)
    parser._expect("=")
    parser._expect("default")
    parser._expect(";")
    _record(definition, COPY_ASSIGNMENT if operand == "copy" else MOVE_ASSIGNMENT, coord, nonthrowing)


def _record(definition, name, coord, nonthrowing):
    if name in definition.defaulted_copies:
        raise CppDiagnostic("cpp.redeclaration", "a " + name + " cannot be redeclared in its class", coord)
    definition.defaulted_copies[name] = coord
    if definition.access != "public":
        definition.defaulted_copy_access[name] = definition.access
    if nonthrowing:
        definition.nonthrowing_copies.add(name)


def restricted(definition, assignment):
    """Whether a defaulted copy or move of this kind is not public."""
    kind = "assignment" if assignment else "constructor"
    return any([name.endswith(kind) for name in definition.defaulted_copy_access])


def accessible(definition, owner, name, inherited):
    """[class.copy.ctor]/10: whether the class can use this function of `owner`, the class of a base or of a member."""
    from pcc.frontends.cpp.inheritance import member_accessible
    access = owner.definition.defaulted_copy_access.get(name)
    named = definition.dtype if inherited else owner
    return access is None or member_accessible(definition.scope, owner, access, named, named)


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
    """Require a constructor that is not a defaulted copy, which suppresses the default constructor."""
    for name in (COPY_CONSTRUCTOR, MOVE_CONSTRUCTOR):
        if name in definition.defaulted_copies and not definition.constructors.overloads:
            unsupported("a class whose only constructors are defaulted copies is not implemented",
                        definition.defaulted_copies[name])
