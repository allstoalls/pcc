"""Types of a function template's signature that hold a dependent expression.

N4659 [temp.over.link]/4-6, [temp.deduct]/8, [temp.deduct.type]/5. In

    template<class T, EnableIf<sizeof(T) == 4> * = nullptr> If<IsSame<T, float>(), int, T> f(T);

both template-ids have an argument that is an expression over T. The typed
patterns of templates.py describe types, not expressions. Such a type-specifier
keeps its tokens instead, as the bodies of retained_templates.py do, and is
parsed for each specialization with the template parameters declared as their
arguments.

Two such types are equivalent if their tokens are the same, with each template
parameter compared by its position. Nothing is deduced from the type. Where a
call leaves a parameter without an argument that another form of the type could
supply, that call is diagnosed.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, noted
from pcc.frontends.cpp.sema import declaration_serial
from pcc.frontends.cpp.template_defaults import named_symbol, names_template

_OPERATORS = frozenset(("!", "~", "+", "-", "/", "%", "==", "!=", "<=", ">=", "||", "?", "|", "^", "<<", ".", "->",
                        "sizeof", "alignof", "noexcept", "decltype", "static_cast", "const_cast",
                        "reinterpret_cast", "true", "false", "nullptr", "{"))
_VALUES = ("value", "enumerator", "template-value", "template-constant", "function", "variable-template")


class RetainedType:
    """The tokens of one type-specifier and the parameters that it can name."""

    cpp_dependent_type = True
    cpp_retained_type = True

    def __init__(self, parser, tokens, parameters, scope):
        self.parser, self.tokens, self.scope = parser, tuple(tokens), scope
        self.parameters = tuple(parameters)
        self.serial = declaration_serial()
        self.coord = self.tokens[0].coord
        indices = {parameter.name: parameter.index for parameter in self.parameters if parameter.name}
        key, named = [], set()
        for position, token in enumerate(self.tokens):
            index = indices.get(token.value) if token.kind == "ID" else None
            if index is None or position and self.tokens[position - 1].value in (":", "::"):
                key.append(token.value)
            else:
                key.append(index)
                named.add(index)
        self.key, self.named = tuple(key), frozenset(named)

    def private_name(self):
        """A type name for the symbol of an internal function, unique to the tokens.

        FNV-1a of the key. No other unit can refer to such a symbol, so the
        name does not need the encoding of the expression.
        """
        digest = 0xcbf29ce484222325
        for byte in "\0".join("$" + str(part) if isinstance(part, int) else part for part in self.key).encode():
            digest = ((digest ^ byte) * 0x100000001b3) & 0xffffffffffffffff
        return "pcc_type_" + format(digest, "016x")

    def bind(self, arguments):
        """The type for these template arguments, or this type while one that it names is unknown."""
        from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
        from pcc.frontends.cpp.templates import VALUE_ARGUMENTS, dependent
        given = [(parameter, argument) for parameter, argument in zip(self.parameters, arguments)
                 if argument is not None]
        if not self.named <= {parameter.index for parameter, _ in given}:
            return self
        if any(parameter.index in self.named and not isinstance(argument, VALUE_ARGUMENTS) and dependent(argument)
               for parameter, argument in given):
            raise CppDiagnostic("cpp.unsupported.class-templates",
                                "this type does not yet accept a dependent template argument", self.coord)
        parser = self.parser
        scope = parameter_scope(self.scope, [parameter for parameter, _ in given], [argument for _, argument in given])
        saved = enter(parser, self.tokens, scope, scope, self.serial)
        try:
            dtype = parser._type(check_lowering=False)
            if parser._peek().kind != "EOF":
                raise CppDiagnostic("cpp.unsupported.syntax", "this type-specifier is not implemented",
                                    parser._peek().coord)
            return dtype
        except CppDiagnostic as error:
            raise noted(error, "in the signature of a function template")
        finally:
            leave(parser, saved)


def here(parser):
    """Whether the type-specifier at the cursor keeps its tokens."""
    return parser.signature_parameters is not None and ahead(
        parser, parser.cursor.position, parser.signature_parameters[0])


def take(parser, typename):
    """The type-specifier at the cursor. `typename` is the token before it, if any."""
    from pcc.frontends.cpp.parser import CppToken
    parameters, scope = parser.signature_parameters
    index, half = _Reader(parser, parameters).specifier(parser.cursor.position)
    tokens = list(parser.cursor.tokens[parser.cursor.position:index])
    if typename is not None:
        tokens.insert(0, typename)
    parser.cursor.position = index
    if half:
        tokens.append(CppToken(parser._peek().kind, ">", parser._peek().coord))
        parser.cursor.take_half()
    return RetainedType(parser, tokens, parameters, scope)


def ahead(parser, index, parameters):
    """Whether a type-specifier that this module owns starts at `index`."""
    reader = _Reader(parser, parameters)
    return reader.specifier(index) is not None and reader.needs_arguments


def arguments_end(parser, index, parameters):
    """The index after the template-argument-list whose `<` is at `index`."""
    position, _ = _Reader(parser, parameters)._list(index)
    return position[0]


class _Reader:
    """Finds the end of a type-specifier, and the arguments that are expressions.

    A position is a token index, and whether the first half of the `>>` there
    has already ended a template-argument-list.
    """

    def __init__(self, parser, parameters):
        self.parser, self.tokens = parser, parser.cursor.tokens
        self.names = {parameter.name: parameter for parameter in parameters if parameter.name}
        self.needs_arguments = False

    def specifier(self, index):
        from pcc.frontends.cpp.parser import _KEYWORDS
        tokens = self.tokens
        index += tokens[index].value == "typename"
        parameter, depth, position = None, 0, (self._separator(index), 0)
        while True:
            index = position[0] + (tokens[position[0]].value == "template")
            token = tokens[index]
            if position[1] or token.kind != "ID" or token.value in _KEYWORDS:
                return None
            if not depth and self._parameter(index) is not None:
                parameter = token
            position, depth = (index + 1, 0), depth + 1
            if tokens[index + 1].value == "<" and names_template(self.parser, index):
                position, named = self._list(index + 1)
                if parameter is not None or named and self._alias_of_expression(index):
                    self.needs_arguments = True
            following = position[0] if position[1] else self._separator(position[0])
            if following == position[0] or tokens[following].kind != "ID" and tokens[following].value != "template":
                break
            position = following, 0
        if parameter is not None and depth > 2:
            self.needs_arguments = True
        return position

    def _separator(self, index):
        """The index after the `::` at `index`, or `index`."""
        if self.tokens[index].value == "::":
            return index + 1
        return index + 2 if self.tokens[index].value == self.tokens[index + 1].value == ":" else index

    def _parameter(self, index):
        """The template parameter that this token names."""
        if self.tokens[index].kind != "ID" or self.tokens[index - 1].value in (":", "::"):
            return None
        return self.names.get(self.tokens[index].value)

    def _list(self, index):
        """The end of the template-argument-list, and whether it names a parameter."""
        position, named = (index + 1, 0), False
        while True:
            position, closed, argument_named = self._argument(position)
            named = named or argument_named
            if closed:
                return position, named

    def _argument(self, position):
        tokens, first = self.tokens, position[0]
        depth, expression, named = 0, False, False
        while True:
            index, half = position
            token = tokens[index]
            value = ">" if half else token.value
            if token.kind == "EOF" or not depth and value in (",", ">", ">>"):
                if expression and named:
                    self.needs_arguments = True
                after = (index, 1) if value == ">>" else (index + (token.kind != "EOF"), 0)
                return after, value != ",", named
            position = index + 1, 0
            if value == "<" and names_template(self.parser, index - 1):
                position, inner = self._list(index)
                named = named or inner
                if inner and self._alias_of_expression(index - 1):
                    self.needs_arguments = True
                expression = expression or self._value_of_list(index - 1, position, tokens[first].value)
                continue
            if value in ("(", "["):
                expression = expression or value == "(" and self._parenthesized_value(first, index)
                depth += 1
            elif value in (")", "]", "}"):
                depth -= 1
            elif value in ("*", "&", "&&"):
                expression = expression or self._operand(index - 1, first)
            elif value in _OPERATORS or value in ("<", ">", ">>"):
                expression = True
                depth += value == "{"
            elif self._parameter(index) is not None:
                named = True
                if self._separator(index + 1) != index + 1 and tokens[index - 1].value != "typename":
                    expression = True  # [temp.res]/3: `T::name` is a value.

    def _alias_of_expression(self, index):
        """Whether the alias template at `index` gives a type that is formed from an expression."""
        symbol = named_symbol(self.parser, index)
        return symbol is not None and symbol.kind == "alias-template" and symbol.dtype.names_expression

    def _value_of_list(self, name, position, first):
        """Whether the template-id that ends at `position` begins an expression."""
        if position[1]:
            return False
        if self._separator(position[0]) != position[0]:
            return first != "typename"
        symbol = named_symbol(self.parser, name)
        return symbol is None or symbol.kind not in ("class-template", "alias-template", "type")

    def _parenthesized_value(self, first, index):
        tokens = self.tokens
        if index == first:
            return tokens[index + 2].value != ")"  # `(N)` is the parameter itself.
        if tokens[index - 1].kind == "ID" and self._operand(index - 1, first):
            return True
        with self.parser.cursor.tentative():
            self.parser.cursor.position = index + 1
            return tokens[index + 1].value not in (")", "*", "&", "&&") and not self.parser._is_type(tokens[index + 1])

    def _operand(self, index, first):
        """Whether the token at `index` ends an operand, so that an operator follows."""
        token = self.tokens[index]
        if index < first or token.kind != "ID":
            return index >= first and (token.value == ")" or "_CONST" in token.kind)
        parameter = self._parameter(index)
        if parameter is not None:
            from pcc.frontends.cpp.templates import ValueParameter
            return isinstance(parameter, ValueParameter)
        symbol = named_symbol(self.parser, index)
        return symbol is not None and symbol.kind in _VALUES


def type_id_names_expression(parser, index, pattern):
    """Whether an expression forms the type-id of an alias template, which starts at `index`."""
    if any(token.value == "decltype" for token in pattern.type_id):
        return True
    while parser.cursor.tokens[index].value in ("const", "volatile"):
        index += 1
    return ahead(parser, index, pattern.parameters)
