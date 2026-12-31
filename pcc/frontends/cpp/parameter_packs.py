"""Function templates with template parameter packs.

N4659 [temp.variadic], [temp.arg.explicit]/3, [temp.deduct.call]/1,4,
[temp.deduct.type]/5,9,10, [temp.func.order]/5. A call gives the number of
elements that each pack has. pack_expansion.py then writes the declaration with
that many ordinary template parameters, and the lane of retained_templates.py,
retained_member_templates.py or constructor_templates.py parses it as a template
of its own. Deduction, conversions, instantiation and constant evaluation
need no rule for packs. Such a template is called a variant here.

The declaration that lookup finds is `Symbol.pack_template`'s. It has one element
in each pack, whose types say that they are expansions (PackExpansion). It identifies the
template ([temp.over.link]) and gives the symbol names of the variants. Overload
resolution replaces it with the variant for the call.
"""
from contextlib import contextmanager, nullcontext

from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.elaborated_types import class_ahead
from pcc.frontends.cpp.pack_expansion import Expansion, Group, clauses, ellipsis, read, unsupported
from pcc.frontends.cpp.sema import Symbol, retained_serial
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, FunctionType, MemberPointerType, PointerType, ReferenceType, VolatileType, unqualified,
)

_CLOSING = {"(": ")", "[": "]", "{": "}"}
_OPERANDS = ("decltype", "__attribute__", "alignas", "noexcept", "explicit")


class PackExpansion:
    """The type or template argument `pattern...` in a signature. Nothing is deduced from it or converted to it."""

    cpp_dependent_type = cpp_pack_expansion = True

    def __init__(self, pattern):
        self.pattern = pattern


def balanced_end(tokens, index):
    """The token after the brackets that open at `index`."""
    closing = []
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value in _CLOSING:
            closing.append(_CLOSING[value])
        elif closing and value == closing[-1]:
            closing.pop()
            if not closing:
                return index + 1
        index += 1
    return index


def class_body(tokens, index):
    """The `{` of the class body after the head at `index`, or the `;` or the end of the tokens before one.

    A base clause has its own braces in parentheses and in template arguments: `: A<decltype(T{})>, B<T{}>`.
    """
    angles = 0
    while index < len(tokens) and tokens[index].kind != "EOF" and tokens[index].value != ";":
        value = tokens[index].value
        if value in ("(", "["):
            index = balanced_end(tokens, index)
            continue
        if value == "{":
            end = balanced_end(tokens, index)
            if not angles or end >= len(tokens) or tokens[end].value == ";" or tokens[end].kind in ("ID", "EOF"):
                return index  # `A<a < b> {};` opens two lists and closes one.
            index = end
            continue
        angles = max(0, angles + {"<": 1, ">": -1, ">>": -2}.get(value, 0))
        index += 1
    return index


def header_end(tokens, index):
    """The token after the template parameters whose `<` is at `index`, and whether they declare a pack."""
    depth, pack = 0, False
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value in _CLOSING:
            index = balanced_end(tokens, index)
            continue
        depth += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
        pack = pack or value == "..." and depth == 1
        index += 1
        if depth <= 0:
            break
    return index, pack


def _parameters(tokens, index):
    """The `(` of the function that the declaration at `index` declares, or None."""
    depth = 0
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value == "operator" and not depth:
            from pcc.frontends.cpp.operators import name_end
            index = name_end(tokens, index)
            while tokens[index].value != "(" and tokens[index].value not in (";", "{", "}"):
                index += 1  # The type of a conversion function.
            return index if tokens[index].value == "(" else None
        if value == "(" and not depth and tokens[index - 1].value not in _OPERANDS:
            return index if tokens[index - 1].kind == "ID" else None
        if value in ("=", ";", "{", "}") and not depth:
            return None
        if value in _CLOSING:
            index = balanced_end(tokens, index)
            continue
        depth += {"<": 1, ">": -1, ">>": -2}.get(value, 0)
        index += 1
    return None


def _declaration_end(tokens, index):
    """The token after the function declaration or definition whose parameters open at `index`."""
    initializers = False
    while tokens[index].kind != "EOF":
        value = tokens[index].value
        if value == ";":
            return index + 1
        if value == "{" and not (initializers and (tokens[index - 1].kind == "ID" or tokens[index - 1].value == ">")):
            return balanced_end(tokens, index)
        # The colon of a constructor, and not one of the two in `E<T>::type`.
        initializers = initializers or value == ":" and ":" not in (tokens[index - 1].value, tokens[index + 1].value)
        index = balanced_end(tokens, index) if value in _CLOSING else index + 1
    return index


def ahead(parser):
    """Whether the template parameters at the cursor declare a pack of a function template."""
    tokens = parser.cursor.tokens
    after, pack = header_end(tokens, parser.cursor.position)
    return (pack and tokens[after].value not in ("using", "friend", "template") and not class_ahead(tokens, after)
            and _parameters(tokens, after) is not None)


def parse(parser, definition):
    """The function template whose `template` is before the cursor."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    opening = _parameters(tokens, header_end(tokens, start)[0])
    end = _declaration_end(tokens, opening)
    declaration = Declaration(parser, definition, tokens[start - 1:end], tokens[opening])
    parser.cursor.position = end
    declaration.declare()


class Declaration:
    """One declaration of a function template with a pack, or its definition."""

    def __init__(self, parser, definition, tokens, opening):
        self.parser, self.definition = parser, definition
        self.scope, self.retained = parser.scope, parser.retained_parameters
        self.serial = retained_serial(self.scope)
        # The specialization of a class template whose member this defines (outside_members.py).
        self.instantiation, self.outside = parser.outside_member, parser.kept_definition
        self.name = next(token for token, after in zip(tokens, tokens[1:]) if after is opening)
        self.defines = tokens[-1].value != ";"
        with self._reading(tokens):
            items = read(parser, tokens)
        self.keyword, self.header, self.rest = items[0], items[1], items[2:]
        self.packs = len([clause for clause, _ in clauses(self.header.items)
                          if ellipsis(clause) and ellipsis(clause)[0] + 2 >= len(clause)])
        self.parameters = next(item for item in self.rest if isinstance(item, Group) and item.opening is opening)

    @contextmanager
    def _reading(self, tokens):
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        saved = enter(self.parser, tokens, self.scope, self.retained, self.serial)
        self.parser.outside_member, self.parser.kept_definition = self.instantiation, self.outside
        try:
            with nullcontext() if self.outside is None else self.outside.names(self.instantiation):
                yield
        finally:
            leave(self.parser, saved)

    def bind(self, counts, encoding=False):
        """Declare the template with these numbers of elements in its packs."""
        expansion = Expansion(self.parser, counts, encoding)
        variant = Variant(self, expansion, encoding)
        tokens = [self.keyword, *expansion.write(self.header, self.parameters, self.rest)]
        with self._reading(tokens):
            self.parser.pack_variant = variant
            self.parser._template(self.definition)
            if self.parser._peek().kind != "EOF":
                unsupported(self.parser._peek().coord, "this function template with a parameter pack is not implemented")
        return variant

    def declare(self):
        try:
            variant = self.bind((1,) * self.packs, True)
        except CppDiagnostic as error:
            if not error.code.startswith("cpp.unsupported.") or not self._declare_gap(error):
                raise
            return
        symbol = variant.symbol
        if self.scope.kind == "friend" and not self.defines and symbol.pack_template is not None:
            return  # It names a template that is declared.
        if self.defines:  # The body can name the function itself, but the signature cannot.
            symbol.definition_serial = retained_serial(self.scope)
        if symbol.pack_template is None:
            symbol.pack_template = PackTemplate(symbol, variant)
        symbol.pack_template.add(self)

    def _declare_gap(self, error):
        """[temp.res]/8: a header can declare a template that is not implemented and that nothing calls."""
        if self.definition is not None and self.name.value == self.definition.dtype.name or self.name.kind != "ID":
            return False
        if error.code == "cpp.unsupported.template-id-declarators":
            return False  # This defines a member of a class template, which has a declaration already.
        if self.scope.kind == "friend":
            return False
        scope = self.scope if self.definition is None else self.definition.scope
        group = scope.names.get(self.name.value)
        if group is None:
            group = scope.declare(Symbol(self.name.value, "function", self.name.coord))
            if self.definition is not None:
                group.class_owner, group.access = self.definition.dtype, "public"
        elif group.kind != "function":
            return False
        symbol = Symbol(self.name.value, "function", self.name.coord, parameters=())
        from pcc.frontends.cpp.templates import TypeParameter
        symbol.template_parameters = (TypeParameter(0, "", self.name.coord),)
        symbol.owner, symbol.pack_gap = scope, error
        symbol.declaration_scopes.append(scope)
        if self.definition is not None:
            symbol.class_owner, symbol.access = self.definition.dtype, self.definition.access
            symbol.method_static = symbol.method_const = False
        group.overloads.append(symbol)
        return True


class Variant:
    """What a declaration is being parsed as. It marks the symbol that the parser makes."""

    def __init__(self, declaration, expansion, encoding):
        self.declaration, self.expansion, self.encoding = declaration, expansion, encoding
        self.symbol = None  # The canonical declaration.

    def mark(self, symbol):
        position = self.expansion.position
        if self.encoding:
            symbol.pack_position = tuple(self.expansion.declared)
        if position is not None:
            symbol.pack_elements = range(position, position + self.expansion.length)
            if self.encoding:
                parameters = list(symbol.parameters)
                parameters[position] = PackExpansion(parameters[position])
                symbol.parameters = tuple(parameters)


class PackTemplate:
    """All declarations of one function template, and its variants."""

    def __init__(self, symbol, variant):
        self.symbol, self.packs = symbol, tuple(variant.expansion.declared)
        self.position, self.others = variant.expansion.position, variant.expansion.others
        self.declarations, self.variants = [], {}

    def add(self, declaration):
        self.declarations.append(declaration)
        for counts, symbol in list(self.variants.items()):
            self._bind(declaration, counts, symbol)

    def _bind(self, declaration, counts, previous):
        """Declare the variant apart from the other functions with its name."""
        origin = self.symbol
        owner = getattr(origin, "class_owner", None)
        definition = None if owner is None else owner.definition
        if definition is not None:
            access, definition.access = definition.access, origin.access
            templates = len(definition.member_templates)
        befriending = declaration.scope.kind == "friend"
        if getattr(origin, "constructor", False):
            overloads = definition.constructors.overloads
            definition.constructors.overloads = [] if previous is None else [previous]
        else:
            names = (definition.scope if definition is not None
                     else declaration.scope.home if befriending else declaration.scope).names
            group = names.pop(origin.name, None)  # Only argument-dependent lookup finds a friend.
            if previous is not None:
                names[origin.name] = _alike(origin if group is None else group)
                names[origin.name].overloads.append(previous)
            if befriending:
                declaration.scope.declares_variant = True
        try:
            variant = declaration.bind(counts)
        finally:
            if definition is not None:
                definition.access = access
                del definition.member_templates[templates:]
            if getattr(origin, "constructor", False):
                definition.constructors.overloads = overloads
            elif group is None:
                names.pop(origin.name, None)
            else:
                names[origin.name] = group
            if befriending:
                declaration.scope.declares_variant = False
        symbol = variant.symbol
        symbol.pack_variant = (self, counts)
        symbol.pack_placeholder = variant.expansion.placeholder
        symbol.pack_parameters = frozenset(variant.expansion.elements)
        if hasattr(origin, "deduction_rank"):  # A guide of deduction_guides.py.
            symbol.deduction_rank, symbol.constructor_explicit = origin.deduction_rank, origin.constructor_explicit
        if declaration.defines:
            symbol.definition_serial = origin.definition_serial
        return symbol

    def _counts(self, arguments, explicit):
        """The numbers of elements for a call with these argument types, or None if there is no such call.

        Without argument types a template-id gives all of them.
        """
        # [temp.arg.explicit]/9: the first pack takes all the explicit arguments after those before it.
        named = max(0, len(explicit or ()) - self.packs[0])
        found = {}
        if arguments is not None:
            lengths = _Lengths(self, explicit, found)
            lengths.collect(self.symbol.parameters, arguments)
            if lengths.mismatch:
                return None
            if self.position is not None and self.position == self.others:
                # [temp.deduct.type]/5: a function parameter pack before another parameter is not deduced.
                for index in _parameters_in(self.symbol.parameters[self.position].pattern):
                    found.setdefault(index, set()).add(max(0, len(arguments) - self.others))
        counts = []
        for position in self.packs:
            lengths = found.get(position, {0 if counts else named})
            if len(lengths) > 1 or not counts and min(lengths) < named:
                return None
            counts += lengths
        return tuple(counts)

    def variant(self, arguments, explicit):
        counts = self._counts(arguments, explicit)
        if counts is None:
            return None
        if counts not in self.variants:
            variant = None
            for declaration in self.declarations:
                variant = self._bind(declaration, counts, variant)
            self.variants[counts] = variant
        return self.variants[counts]


def _parts(dtype):
    """The types that this type is made of."""
    if isinstance(dtype, (ConstType, VolatileType)):
        return [dtype.base]
    if isinstance(dtype, PointerType):
        return [dtype.pointee]
    if isinstance(dtype, ReferenceType):
        return [dtype.referent]
    if isinstance(dtype, ArrayType):
        return [dtype.element]
    if isinstance(dtype, MemberPointerType):
        return [dtype.owner, dtype.function]
    if isinstance(dtype, FunctionType):
        return [dtype.result, *dtype.parameters]
    if isinstance(dtype, PackExpansion):
        return [dtype.pattern]
    return dtype.arguments if getattr(dtype, "cpp_template_id_pattern", False) else ()


def _parameters_in(dtype):
    """The indexes of the template parameters that a type names."""
    from pcc.frontends.cpp.templates import TypeParameter, ValueParameter
    if isinstance(dtype, (TypeParameter, ValueParameter)):
        return {dtype.index}
    named = set(getattr(dtype, "named", ()))
    if getattr(dtype, "cpp_template_id_pattern", False) and dtype.symbol.template_parameter is not None:
        named.add(dtype.symbol.template_parameter.index)
    return named.union(*map(_parameters_in, _parts(dtype)))


class _Lengths:
    """Collects the number of elements that the arguments of a call give to each pack.

    An expansion at the end of the arguments of a template-id or of the parameters of a
    function type takes the rest of those of the actual type ([temp.deduct.type]/9,10).
    """

    def __init__(self, template, explicit, found):
        self.template, self.found = template, found
        self.explicit = tuple(explicit or ())[:template.packs[0]]
        self.bindings = None
        self.mismatch = False  # Whether an argument is no specialization of the class template it has to be.

    def collect(self, patterns, arguments):
        for pattern, argument in zip(patterns, arguments):
            if isinstance(pattern, PackExpansion):
                return
            self._visit(pattern, argument, True)

    def _visit(self, pattern, argument, top=False):
        if isinstance(pattern, ReferenceType):
            pattern = pattern.referent
            argument = argument.referent if isinstance(argument, ReferenceType) else argument
        pattern, argument = unqualified(pattern), unqualified(argument)
        if isinstance(pattern, PointerType) and isinstance(argument, PointerType):
            pattern, argument = unqualified(pattern.pointee), unqualified(argument.pointee)
        elif isinstance(argument, PointerType) and isinstance(unqualified(argument.pointee), FunctionType):
            argument = unqualified(argument.pointee)  # A function that a reference takes.
        if isinstance(pattern, FunctionType) and isinstance(argument, FunctionType):
            self._visit(pattern.result, argument.result)
            self._list(pattern.parameters, argument.parameters)
        elif getattr(pattern, "cpp_template_id_pattern", False):
            for owner in self._classes(argument, top):
                if self._names(pattern.symbol, getattr(owner, "template_origin", None)) and self._fits(pattern, owner):
                    self._list(pattern.arguments, owner.template_arguments)
                    break
            else:
                self.mismatch = self.mismatch or (
                    top and not getattr(argument, "cpp_braced_list", False) and bool(_parameters_in(pattern)))
        elif type(pattern) is type(argument) and isinstance(pattern, (ArrayType, MemberPointerType, PointerType)):
            for part, actual in zip(_parts(pattern), _parts(argument)):
                self._visit(part, actual)

    def _classes(self, argument, top):
        """The class of an argument, then those that [temp.deduct.call]/4.3 allows."""
        from pcc.frontends.cpp.inheritance import converted_chain
        return [argument, *(converted_chain(argument) if top and getattr(argument, "cpp_class_type", False) else ())]

    def _names(self, symbol, origin):
        """Whether `symbol` is that template, or a parameter that can stand for it."""
        parameter = symbol.template_parameter
        if parameter is None or origin is None:
            return origin is symbol
        from pcc.frontends.cpp.template_template_parameters import accepts, named
        return accepts(parameter, named(origin))

    def _fits(self, pattern, owner):
        """Whether the template and the arguments before the pack agree with the explicit ones."""
        from pcc.frontends.cpp.templates import TypeParameter, ValueParameter, bind_explicit, type_key
        if self.bindings is None:
            self.bindings = bind_explicit(self.template.symbol.template_parameters[:len(self.explicit)],
                                          self.explicit, self.template.declarations[0].parser.types)
        named = pattern.symbol.template_parameter
        if named is not None and named.index < len(self.bindings) and (
                self.bindings[named.index].symbol is not owner.template_origin):
            return False
        for parameter, argument in zip(pattern.arguments, owner.template_arguments):
            if isinstance(parameter, PackExpansion):
                break
            if isinstance(parameter, (TypeParameter, ValueParameter)) and parameter.index < len(self.bindings) and (
                    type_key(self.bindings[parameter.index]) != type_key(argument)):
                return False
        return True

    def _list(self, patterns, arguments):
        for index, pattern in enumerate(patterns):
            if isinstance(pattern, PackExpansion):
                if index + 1 == len(patterns):
                    for position in _parameters_in(pattern.pattern):
                        self.found.setdefault(position, set()).add(max(0, len(arguments) - index))
                    for argument in arguments[index:]:
                        self._visit(pattern.pattern, argument)
                return
            if index < len(arguments):
                self._visit(pattern, arguments[index])


def _alike(group):
    """An empty overload set for the name of `group`."""
    view = Symbol(group.name, group.kind, group.coord)
    for key in ("class_owner", "access"):
        if hasattr(group, key):
            setattr(view, key, getattr(group, key))
    return view


def require_implemented(group):
    """Report why a template in this overload set was only declared."""
    for candidate in group.overloads:
        if candidate.pack_gap is not None:
            error = candidate.pack_gap
            raise CppDiagnostic(error.code, error.message + " (in the function template '" + group.name + "')",
                                error.coord)


def expanded(group, arguments, explicit=None):
    """The overload set with the variant of each template that has a pack."""
    if all([candidate.pack_template is None and candidate.pack_gap is None for candidate in group.overloads]):
        return group
    require_implemented(group)
    view = _alike(group)
    for candidate in group.overloads:
        if candidate.pack_template is not None:
            try:
                candidate = candidate.pack_template.variant(arguments, explicit)
            except CppDiagnostic as error:
                if error.code.startswith("cpp.unsupported.") or error.code == "cpp.invalid-fold":
                    raise
                continue  # The pack cannot have this many elements.
        if candidate is not None:
            view.overloads.append(candidate)
    return view


def encoded(function, arguments):
    """What a symbol name encodes: the declaration, its arguments, and the packs in them.

    Those are the position, the number of elements and the type of the values of each.
    """
    if function.pack_variant is None:
        return function, arguments, ()
    template, counts = function.pack_variant
    packs, before = [], 0
    for position, count in zip(template.packs, counts):
        element = template.symbol.template_parameters[position]
        packs.append((position + before, count, getattr(element, "dtype", None)))
        before += count - 1
    return template.symbol, () if function.pack_placeholder else arguments, packs
