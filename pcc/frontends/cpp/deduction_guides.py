"""Class template argument deduction ([over.match.class.deduct], [temp.deduct.guide]).

`C x(a, b);`, `C x{a};`, `C x = a;`, `C(a)` and `C{a}`, where C names a class
template without arguments, deduce them from the initializer. The candidates are
function templates that return a specialization of C: the deduction guides of
the source, one for each constructor of the primary template, and the copy
deduction candidate. Each is declared from tokens, as a function template with a
trailing result type that no source can name, and overload resolution selects
one of them. None is ever called.

A guide `explicit C(P) -> C<A>;` becomes `auto guide(P) -> C<A>`. A constructor
`C(P)` becomes `template <the parameters of C> auto guide(P) -> C<those
parameters>`, where P no longer stands in the scope of the class: an alias member
is replaced by its type, another member type by `typename C<...>::name`, and the
name of the class by `C<...>`.

Explicit gaps: placeholders with `static` or `constexpr` or at namespace scope,
aggregates without a guide, alias templates, guides that are members, and
constructors whose signature these tokens do not express.
"""
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.parameter_packs import balanced_end, class_body, header_end
from pcc.frontends.cpp.sema import Symbol, declaration_serial
from pcc.frontends.cpp.types import qualify_const, unqualified

# [over.match.best]: guides are preferred, then the copy deduction candidate,
# then the constructors that are not templates.
GUIDE, COPY, CONSTRUCTOR, CONSTRUCTOR_TEMPLATE = range(4)
_ACCESS = ("public", "protected", "private")
_OPENING = ("(", "[", "{")


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.class-template-deduction", message, coord)


def rank(candidate):
    """Its place in the order above; every function that is no such candidate has the same."""
    return getattr(candidate, "deduction_rank", GUIDE)


def _token(kind, value, coord):
    from pcc.frontends.cpp.parser import CppToken
    return CppToken(kind, value, coord)


def _guide_name(name):
    return "__pcc_deduction_guide_" + name


# ------------------------------------------------------------ declarations

def guide_ahead(parser):
    """The template that the declaration here gives a deduction guide, or None."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    if tokens[index].value == "template":
        if tokens[index + 1].value != "<" or tokens[index + 2].value == ">":
            return None
        index = header_end(tokens, index + 1)[0]
    if tokens[index].value == "explicit":
        index += 1
    if tokens[index].kind != "ID" or tokens[index + 1].value != "(":
        return None
    if tokens[balanced_end(tokens, index + 1)].value != "->":
        return None
    symbol = parser.scope.names.get(tokens[index].value)
    return symbol if symbol is not None and symbol.kind == "class-template" else None


def declare_guide(parser, template):
    """Take the deduction guide ahead."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    start = index
    if tokens[index].value == "template":
        index = header_end(tokens, index + 1)[0]
    header, explicit = tokens[start:index], tokens[index].value == "explicit"
    index += explicit
    name = tokens[index]
    end = balanced_end(tokens, index + 1)
    parameters, result = tokens[index + 1:end], end
    while tokens[end].value != ";":
        if tokens[end].kind == "EOF" or tokens[end].value == "{":
            raise CppDiagnostic("cpp.invalid-deduction-guide", "a deduction guide ends with ';'", tokens[end].coord)
        end += 1
    if tokens[result + 1].value != name.value or tokens[result + 2].value != "<":
        raise CppDiagnostic("cpp.invalid-deduction-guide",
                            "the result of a deduction guide is a specialization of its template", tokens[result].coord)
    guide = _declare(parser, parser.scope, _guide_name(name.value), header, parameters, tokens[result:end], name.coord,
                     declaration_serial())
    guide.deduction_rank, guide.constructor_explicit = GUIDE, explicit
    template.dtype.guides.append(guide)
    parser.cursor.position = end + 1


def _declare(parser, scope, name, header, parameters, result, coord, serial):
    """Declare `header auto name parameters result` in `scope`, and return the new function."""
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    source = [*header, _token("ID", "auto", coord), _token("ID", name, coord), *parameters, *result]
    # Only a definition can have default template arguments here. It is never bound.
    source += [_token("{", "{", coord), _token("}", "}", coord)] if header else [_token(";", ";", coord)]
    previous = scope.names.get(name)
    known = [] if previous is None else list(previous.overloads)
    saved = enter(parser, source, scope, None, serial)
    try:
        if header:
            parser._template()
        else:
            parser._declarations(single=True)
    finally:
        leave(parser, saved)
    declared = scope.names.get(name)
    added = [] if declared is None else [item for item in declared.overloads if item not in known]
    if len(added) != 1:
        raise CppDiagnostic("cpp.redeclaration", "this deduction guide is already declared", coord)
    return added[0]


# ------------------------------------------------------------ constructors

class _Members:
    """What the tokens of a class body say about its constructors and member types."""

    def __init__(self, name, tokens):
        self.name, self.tokens = name, tokens
        self.aliases, self.types = {}, set()
        self.constructors = []  # (the member template's header, the parameters, whether it is explicit)
        self._scan(class_body(tokens, 0) + 1)

    def _scan(self, index):
        tokens = self.tokens
        while index < len(tokens) - 1:
            token = tokens[index]
            if token.value in _ACCESS and tokens[index + 1].value == ":":
                index += 2
            elif token.value == ";":
                index += 1
            else:
                self._member(index)
                index = self._end(index)

    def _end(self, index):
        """The token after the member declaration at `index`."""
        tokens = self.tokens
        while index < len(tokens) - 1:
            value = tokens[index].value
            if value == ";":
                return index + 1
            if value in _OPENING:
                index = balanced_end(tokens, index)
                if value == "{" and tokens[index].value not in (";", ",", "{", ")"):
                    return index  # a function body
                continue
            index += 1
        return index

    def _member(self, index):
        tokens, header = self.tokens, ()
        if tokens[index].value == "using" and tokens[index + 2].value == "=":
            self.aliases[tokens[index + 1].value] = tokens[index + 3:self._end(index) - 1]
            return
        if tokens[index].value == "typedef":
            end = self._end(index) - 1
            if tokens[end - 1].kind == "ID" and not any(token.value in _OPENING for token in tokens[index:end]):
                self.aliases[tokens[end - 1].value] = tokens[index + 1:end - 1]
            return
        if tokens[index].value in ("struct", "class", "union", "enum"):
            index += 1 + (tokens[index + 1].value in ("struct", "class"))
            if tokens[index].kind == "ID":
                self.types.add(tokens[index].value)
            return
        if tokens[index].value == "template" and tokens[index + 1].value == "<":
            end = header_end(tokens, index + 1)[0]
            header, index = tokens[index:end], end
        explicit = False
        while tokens[index].value in ("explicit", "constexpr", "inline", "__attribute__", "["):
            explicit = explicit or tokens[index].value == "explicit"
            index = (balanced_end(tokens, index) if tokens[index].value == "[" else
                     balanced_end(tokens, index + 1) if tokens[index + 1].value == "(" and tokens[index].value != "inline"
                     else index + 1)
        if tokens[index].value == self.name and tokens[index + 1].value == "(":
            self.constructors.append((header, tokens[index + 1:balanced_end(tokens, index + 1)], explicit))


def _items(header, coord):
    """(declaration, default, name, whether it is a pack) of each parameter of `template <...>`."""
    # A header that ends in `>>` also closes the template-id of its last default.
    closing = [_token(">", ">", coord)] if header[-1].value == ">>" else []
    inner, items, depth, start, index = [*header[2:-1], *closing], [], 0, 0, 0
    closed = (*inner, _token("EOF", "", coord))
    while index <= len(inner):
        value = inner[index].value if index < len(inner) else ","
        if value in _OPENING:
            index = balanced_end(closed, index)
            continue
        if value == "," and not depth:
            if inner[start:index]:
                items.append(inner[start:index])
            start = index + 1
        depth += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
        index += 1
    found = []
    for position, item in enumerate(items):
        equals = next((at for at, token in enumerate(item) if token.value == "="), len(item))
        written, default = list(item[:equals]), list(item[equals:])
        # `class T`, `int N`, `class`, `std::size_t` or `typename T::type`: the last name of
        # a declaration with more than its type is that of the parameter.
        if (len(written) < 2 or written[-1].kind != "ID" or written[-2].value == ":"
                or written[-1].value in ("class", "typename")):
            written.append(_token("ID", "__pcc_guide_parameter_" + str(position), coord))
        found.append((written, default, written[-1], any(token.value == "..." for token in written)))
    return found


def _header_parameters(headers, coord):
    """The header of the definition with a name and every default for its parameters
    ([temp.param]/14), and those names as template arguments."""
    items = _items(headers[-1], coord)
    for header in headers[:-1]:
        earlier = _items(header, coord)
        names = {old[2].value: new[2] for old, new in zip(earlier, items)}
        for old, new in zip(earlier, items):
            if old[1] and not new[1]:
                new[1].extend(names.get(token.value, token) if token.kind == "ID" else token for token in old[1])
    source, arguments = list(headers[-1][:2]), [_token("<", "<", coord)]
    for position, (written, default, name, pack) in enumerate(items):
        if position:
            source.append(_token(",", ",", coord))
            arguments.append(_token(",", ",", coord))
        source.extend([*written, *default])
        arguments.append(name)
        if pack:
            arguments.append(_token("...", "...", coord))
    source.append(_token(">", ">", coord))
    arguments.append(_token(">", ">", coord))
    return source, arguments


def _outside(tokens, members, owner, arguments, coord, seen=()):
    """These tokens of the class body, written for the scope that the class is in."""
    result, trailing_const = [], False
    for index, token in enumerate(tokens):
        previous = tokens[index - 1].value if index else None
        qualified = previous in (":", ".", "->")
        following = tokens[index + 1].value if index + 1 < len(tokens) else None
        if token.kind != "ID" or qualified or token.value in seen:
            result.append(token)
        elif token.value == owner.value and following != "<":
            result.extend([owner, *arguments])
        elif token.value in members.aliases:
            constant = bool(result) and result[-1].value == "const"
            if constant:
                trailing_const = result.pop()
            result.extend(_outside(members.aliases[token.value], members, owner, arguments, coord,
                                   (*seen, token.value)))
            if constant:
                result.append(trailing_const)
        elif token.value in members.types:
            result.extend([_token("TYPENAME", "typename", coord), owner, *arguments, _token(":", ":", coord),
                           _token(":", ":", coord), token])
        else:
            result.append(token)
    return result


def _candidates(parser, template, coord):
    """The candidates that the primary template itself gives: those of its constructors, and copies."""
    pattern = template.dtype
    # [over.match.class.deduct]/1: a template that is not defined has the candidate of a default
    # constructor. A use after its definition has the constructors.
    defined = pattern.members is not None
    if defined in pattern.constructor_guides:
        return pattern.constructor_guides[defined]
    body = (_token("{", "{", coord), _token("}", "}", coord)) if not defined else (
        pattern.member_tokens if pattern.retained_body is None else pattern.retained_body)
    if not pattern.headers or body is None:
        unsupported(coord, "this class template has no retained definition to deduce arguments from")
    owner = _token("ID", pattern.name, coord)
    header, arguments = _header_parameters(pattern.headers, coord)
    members = _Members(pattern.name, body)
    result = [_token("->", "->", coord), owner, *arguments]
    opening, closing = _token("(", "(", coord), _token(")", ")", coord)
    sources = [((), parameters, explicit, inner) for inner, parameters, explicit in members.constructors]
    guides = [(COPY, header, [opening, owner, *arguments, closing], False)]
    if not sources:
        guides.append((CONSTRUCTOR, header, [opening, closing], False))
    for _, parameters, explicit, inner in sources:
        joined = header if not inner else [*header[:-1], _token(",", ",", coord),
                                           *_outside(inner[2:], members, owner, arguments, coord)]
        guides.append((CONSTRUCTOR_TEMPLATE if inner else CONSTRUCTOR, joined,
                       _outside(parameters, members, owner, arguments, coord), explicit))
    pattern.constructor_guides[defined] = found = []
    prefix = _guide_name(pattern.name) + ("_" if defined else "_undefined_")
    for number, (place, joined, parameters, explicit) in enumerate(guides):
        try:
            guide = _declare(parser, pattern.scope, prefix + str(number), joined, parameters,
                             result, coord, pattern.definition_serial or declaration_serial())
        except CppDiagnostic as error:
            found.append(_Unexamined(error, parameters))
            continue
        guide.deduction_rank, guide.constructor_explicit = place, explicit
        found.append(guide)
    return found


class _Unexamined:
    """A constructor whose signature these candidates cannot express."""

    def __init__(self, error, parameters):
        self.error = error
        inner, depth, commas = parameters[1:-1], 0, 0
        for token in inner:
            depth += {"(": 1, "[": 1, "{": 1, "<": 1, ")": -1, "]": -1, "}": -1, ">": -1, ">>": -2}.get(token.value, 0)
            commas += token.value == "," and not depth
        self.count = commas + 1 if inner and [token.value for token in inner] != ["void"] else 0
        self.open = any(token.value in ("...", "=") for token in inner)

    def takes(self, count):
        return self.open or count == self.count


# -------------------------------------------------------------- deduction

def _explicit(candidate):
    return getattr(candidate.template_origin or candidate, "constructor_explicit", False)


def deduce(parser, template, arguments, coord, *, listed=False, copied=False):
    """The specialization of `template` for this initializer. A list of clauses is `listed`."""
    from pcc.frontends.cpp.braced_lists import select
    from pcc.frontends.cpp.sema import resolve_overload
    from pcc.frontends.cpp.array_references import argument_types
    candidates = [*template.dtype.guides, *_candidates(parser, template, coord)]
    unexamined = [item for item in candidates if isinstance(item, _Unexamined)]
    group = Symbol(template.name, "function", coord)
    group.overloads = [item for item in candidates if not isinstance(item, _Unexamined)
                       and not (copied and not listed and item.constructor_explicit)]
    if (listed and len(arguments) == 1 and is_class_type(arguments[0].dtype)
            and getattr(unqualified(arguments[0].dtype), "template_origin", None) is template):
        return unqualified(arguments[0].dtype)  # [over.match.class.deduct]/1: one element of such a type
    try:
        if listed:
            selected, _ = select(None, group, arguments, parser.types, coord)
        else:
            selected = resolve_overload(group, argument_types(arguments), parser.types, coord,
                                        [item.null_pointer for item in arguments],
                                        [item.lvalue or item.assignment_result for item in arguments])
    except CppDiagnostic as error:
        for item in unexamined:
            if item.takes(len(arguments)):
                raise item.error
        if listed and arguments and not any(rank(item) >= CONSTRUCTOR and item.parameters for item in group.overloads):
            unsupported(coord, "deducing the arguments of an aggregate class template from its elements is not "
                               "implemented")  # [over.match.class.deduct]/1.8 (C++20)
        raise CppDiagnostic(error.code, error.message + " (deducing the arguments of class template '"
                            + template.name + "')", error.coord)
    for item in unexamined:
        if item.takes(len(arguments)) and rank(selected.template_origin or selected) != GUIDE:
            raise item.error
    if copied and _explicit(selected):
        raise CppDiagnostic("cpp.explicit-constructor", "copy initialization cannot use an explicit deduction guide",
                            coord)
    return unqualified(selected.dtype)


def template_ahead(parser):
    """The class template C of a declaration `[const] C name initializer` here, or None."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    index = start
    while tokens[index].value == "const":
        index += 1
    end = _name_end(tokens, index)
    if (tokens[end].kind != "ID" or tokens[end + 1].kind != "ID"
            or tokens[end + 2].value not in ("=", "(", "{", ";")):
        return None
    parser.cursor.position = index
    try:
        return _named_template(parser, end)
    finally:
        parser.cursor.position = start


def declared_type(parser, template):
    """Take `[const] C` and return the class that its declarators deduce."""
    constant = parser._accept("const") is not None
    token = parser._peek()
    parser._name()
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        unsupported(token.coord, "class template argument deduction is not implemented in this template definition")
    dtype = _of_declarators(parser, template)
    return qualify_const(dtype) if constant else dtype


def _of_declarators(parser, template):
    """The class that every declarator here deduces. Nothing is consumed."""
    from pcc.frontends.cpp.sema import Scope
    position, parent = parser.cursor.position, parser.scope
    parser.scope = Scope(parent)
    parser.unevaluated_depth += 1
    depth, parser.placeholder_depth = parser.placeholder_depth, parser.unevaluated_depth
    deduced = None
    try:
        while True:
            name = parser._identifier()
            parser.scope.declare(Symbol(name.value, "placeholder", name.coord))
            dtype = _of_initializer(parser, template, name.coord)
            if deduced is not None and deduced is not dtype:
                raise CppDiagnostic("cpp.invalid-placeholder",
                                    "the declarators of a placeholder type deduce different types", name.coord)
            deduced = dtype
            if not parser._accept(","):
                break
            parser.scope.names[name.value] = Symbol(name.value, "value", name.coord, dtype=dtype)
        if parser._peek().value != ";" and parser._peek() is not parser.condition_end:
            unsupported(parser._peek().coord, "this initializer of a deduced class type is not implemented")
    finally:
        parser.unevaluated_depth -= 1
        parser.placeholder_depth = depth
        parser.scope = parent
        parser.cursor.position = position
    return deduced


def _of_initializer(parser, template, coord):
    """The class for the initializer here, which is consumed."""
    copied = parser._accept("=") is not None
    if parser._peek().value in ("(", "{") and not copied or parser._peek().value == "{":
        return _of_arguments(parser, template, coord, copied=copied)
    if copied:
        from pcc.frontends.cpp.constructors import parse_constructor_argument
        return deduce(parser, template, [parse_constructor_argument(parser)], coord, copied=True)
    return deduce(parser, template, [], coord)


def _of_arguments(parser, template, coord, *, copied=False):
    from pcc.frontends.cpp.braced_lists import arguments_of
    from pcc.frontends.cpp.initializers import parse_initializer_list
    if parser._peek().value == "{":
        return deduce(parser, template, arguments_of(parse_initializer_list(parser)), coord, listed=True, copied=copied)
    from pcc.frontends.cpp.class_values import parse_call_arguments
    from pcc.frontends.cpp.constructors import parse_constructor_argument
    return deduce(parser, template, parse_call_arguments(parser, parse_constructor_argument), coord)


def converted_type(parser, template, coord):
    """The class that `C(a)` or `C{a}` makes, with the cursor at the `(` or `{`, which is not consumed."""
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        unsupported(coord, "class template argument deduction is not implemented in this template definition")
    position, depth = parser.cursor.position, parser.placeholder_depth
    if parser.unevaluated_depth == parser.placeholder_depth:
        parser.placeholder_depth += 1
    parser.unevaluated_depth += 1
    try:
        return _of_arguments(parser, template, coord)
    finally:
        parser.unevaluated_depth -= 1
        parser.placeholder_depth = depth
        parser.cursor.position = position


def conversion_ahead(parser):
    """The class template C of `C(...)` or `C{...}` here, or None."""
    tokens, index = parser.cursor.tokens, _name_end(parser.cursor.tokens, parser.cursor.position)
    return _named_template(parser, index) if tokens[index + 1].value in ("(", "{") else None


def _name_end(tokens, index):
    """The last identifier of the possibly qualified name at `index`."""
    if tokens[index].value == ":" and tokens[index + 1].value == ":":
        index += 2
    while tokens[index].kind == "ID" and tokens[index + 1].value == ":" and tokens[index + 2].value == ":":
        index += 3
    return index


def _named_template(parser, end):
    """The class template that the name from the cursor to `end` names, or None."""
    from pcc.frontends.cpp.parser import _KEYWORDS
    tokens, start = parser.cursor.tokens, parser.cursor.position
    if tokens[end].kind != "ID" or tokens[end].value in _KEYWORDS:
        return None
    if start == end:
        symbol = parser.scope.lookup(tokens[end].value)
    else:
        with parser.cursor.tentative():
            symbol = parser.scope.resolve_name(parser._name())
    return symbol if symbol is not None and symbol.kind == "class-template" else None


def allocated_type(parser):
    """Take the C of `new C(...)` or `new C{...}` and return the class, or None."""
    template = conversion_ahead(parser)
    if template is None:
        return None
    coord = parser._name().coord
    return converted_type(parser, template, coord)
