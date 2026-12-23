"""Function templates with a template parameter pack.

N4659 [temp.variadic], [temp.arg.explicit]/3, [temp.deduct.call]/1,
[temp.deduct.type]/5,9,10, [temp.func.order]/5. A call gives the number of
elements that the pack has. pack_expansion.py then writes the declaration with
that many ordinary template parameters, and the lane of retained_templates.py,
retained_member_templates.py or constructor_templates.py parses it as a template
of its own. Deduction, conversions, instantiation and constant evaluation
need no rule for packs. Such a template is called a variant here.

The declaration that lookup finds is `Symbol.pack_template`'s. It has one element,
whose types say that they are expansions (PackExpansion). It identifies the
template ([temp.over.link]) and gives the symbol names of the variants. Overload
resolution replaces it with the variant for the call.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.pack_expansion import Expansion, Group, read, unsupported
from pcc.frontends.cpp.sema import Symbol, retained_serial
from pcc.frontends.cpp.types import FunctionType, PointerType, ReferenceType, unqualified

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
        initializers = initializers or value == ":"
        index = balanced_end(tokens, index) if value in _CLOSING else index + 1
    return index


def ahead(parser):
    """Whether the template parameters at the cursor declare a pack of a function template."""
    tokens = parser.cursor.tokens
    after, pack = header_end(tokens, parser.cursor.position)
    return (pack and tokens[after].value not in ("using", "class", "struct", "union", "friend", "template")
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
        self.name = next(token for token, after in zip(tokens, tokens[1:]) if after is opening)
        self.defines = tokens[-1].value != ";"
        saved = self._enter(tokens)
        try:
            items = read(parser, tokens)
        finally:
            self._leave(saved)
        self.keyword, self.header, self.rest = items[0], items[1], items[2:]
        self.parameters = next(item for item in self.rest if isinstance(item, Group) and item.opening is opening)

    def _enter(self, tokens):
        from pcc.frontends.cpp.retained_class_templates import enter
        return enter(self.parser, tokens, self.scope, self.retained, self.serial)

    def _leave(self, saved):
        from pcc.frontends.cpp.retained_class_templates import leave
        leave(self.parser, saved)

    def bind(self, count, encoding=False):
        """Declare the template with `count` elements in its pack."""
        expansion = Expansion(self.parser, count, encoding)
        variant = Variant(self, count, expansion, encoding)
        tokens = [self.keyword, *expansion.write(self.header, self.parameters, self.rest)]
        saved = self._enter(tokens)
        try:
            self.parser.pack_variant = variant
            self.parser._template(self.definition)
            if self.parser._peek().kind != "EOF":
                unsupported(self.parser._peek().coord, "this function template with a parameter pack is not implemented")
        finally:
            self._leave(saved)
        return variant

    def declare(self):
        try:
            variant = self.bind(1, True)
        except CppDiagnostic as error:
            if not error.code.startswith("cpp.unsupported.") or not self._declare_gap(error):
                raise
            return
        symbol = variant.symbol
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

    def __init__(self, declaration, count, expansion, encoding):
        self.declaration, self.count, self.encoding = declaration, count, encoding
        self.expansion = expansion
        self.symbol = None  # The canonical declaration.

    def mark(self, symbol):
        position = self.expansion.position
        if self.encoding:
            symbol.pack_position = self.expansion.fixed
        if position is not None:
            symbol.pack_elements = range(position, position + self.count)
            if self.encoding:
                parameters = list(symbol.parameters)
                parameters[position] = PackExpansion(parameters[position])
                symbol.parameters = tuple(parameters)


class PackTemplate:
    """All declarations of one function template, and its variants."""

    def __init__(self, symbol, variant):
        self.symbol, self.fixed = symbol, variant.expansion.fixed
        self.position, self.others = variant.expansion.position, variant.expansion.others
        self.declarations, self.variants = [], {}

    def add(self, declaration):
        self.declarations.append(declaration)
        for count, symbol in list(self.variants.items()):
            self._bind(declaration, count, symbol)

    def _bind(self, declaration, count, previous):
        """Declare the variant apart from the other functions with its name."""
        origin = self.symbol
        owner = getattr(origin, "class_owner", None)
        definition = None if owner is None else owner.definition
        if definition is not None:
            access, definition.access = definition.access, origin.access
            templates = len(definition.member_templates)
        if getattr(origin, "constructor", False):
            overloads, definition.constructors.overloads = definition.constructors.overloads, []
        else:
            names = (declaration.scope if definition is None else definition.scope).names
            group = names.pop(origin.name)
            if previous is not None:
                names[origin.name] = _alike(group)
                names[origin.name].overloads.append(previous)
        try:
            variant = declaration.bind(count)
        finally:
            if definition is not None:
                definition.access = access
                del definition.member_templates[templates:]
            if getattr(origin, "constructor", False):
                definition.constructors.overloads = overloads
            else:
                names[origin.name] = group
        symbol = variant.symbol
        symbol.pack_variant = (self, count)
        symbol.pack_placeholder = variant.expansion.placeholder
        if declaration.defines:
            symbol.definition_serial = origin.definition_serial
        return symbol

    def _count(self, arguments, explicit):
        """The number of elements for a call with these argument types, or None if there is no such call.

        Without argument types a template-id gives all of them.
        """
        named = max(0, len(explicit or ()) - self.fixed)
        if arguments is None:
            return named
        if self.position is None:
            count = _elements(self.symbol.parameters, arguments)
            return named if count is None else count if named <= count else None
        if self.position != self.others:
            return named  # [temp.deduct.type]/5: a pack that is not the last parameter is not deduced.
        count = max(0, len(arguments) - self.others)
        return count if named <= count else None

    def variant(self, arguments, explicit):
        count = self._count(arguments, explicit)
        if count is None:
            return None
        if count not in self.variants:
            variant = None
            for declaration in self.declarations:
                variant = self._bind(declaration, count, variant)
            self.variants[count] = variant
        return self.variants[count]


def _elements(patterns, arguments):
    """The number of elements that a class template-id or a function type among the parameters gives."""
    for pattern, argument in zip(patterns, arguments):
        while isinstance(pattern, (ReferenceType, PointerType)) or unqualified(pattern) is not pattern:
            if isinstance(pattern, PointerType):
                argument = unqualified(argument)
                argument = argument.pointee if isinstance(argument, PointerType) else argument
            pattern = (pattern.referent if isinstance(pattern, ReferenceType)
                       else pattern.pointee if isinstance(pattern, PointerType) else unqualified(pattern))
        argument = unqualified(argument)
        if isinstance(argument, PointerType) and isinstance(unqualified(argument.pointee), FunctionType):
            argument = unqualified(argument.pointee)
        if isinstance(pattern, FunctionType) and isinstance(argument, FunctionType):
            formals, actuals = pattern.parameters, argument.parameters
        elif getattr(pattern, "cpp_template_id_pattern", False):
            formals, actuals = pattern.arguments, getattr(argument, "template_arguments", ()) or ()
        else:
            continue
        if formals and isinstance(formals[-1], PackExpansion):
            return max(0, len(actuals) - len(formals) + 1)
    return None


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
    """What a symbol name encodes: the declaration, its arguments, and the pack in them.

    That is its position, its number of elements and the type of its values.
    """
    if function.pack_variant is None:
        return function, arguments, None
    template, count = function.pack_variant
    element = template.symbol.template_parameters[template.fixed]
    pack = template.fixed, count, getattr(element, "dtype", None)
    return template.symbol, () if function.pack_placeholder else arguments, pack
