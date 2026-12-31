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

The trailing result type `-> decltype(a == b)` also names the parameters of the
function. They are declared with their types for these template arguments. An
operand that is not valid for them removes the candidate ([temp.deduct]/8).

A class template-id such as `Vec<T, sizeof(T) * 2>` is a pattern with one
argument that keeps its tokens. `T` is still deduced from the first argument.
The second one is a non-deduced context: the call checks the substituted type.

A type argument of a class partial specialization keeps its tokens as a whole
where nothing can be deduced from it, as in `D<T, void_t<typename T::type>>`. The
other arguments give the parameters. The specialization then matches if its
tokens form the actual argument, and does not if they form no type.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure, noted
from pcc.frontends.cpp.sema import Symbol, retained_serial
from pcc.frontends.cpp.template_defaults import named_symbol, names_template
from pcc.frontends.cpp.types import ConstType, PointerType, ReferenceType, array_type, pointer_type, unqualified

_OPERATORS = frozenset(("!", "~", "+", "-", "/", "%", "==", "!=", "<=", ">=", "<=>", "||", "?", "|", "^", "<<", ".", "->",
                        "sizeof", "alignof", "noexcept", "decltype", "static_cast", "const_cast",
                        "reinterpret_cast", "true", "false", "nullptr", "{"))
_VALUES = ("value", "enumerator", "template-value", "template-constant", "function", "variable-template")


# What an expression reports when it is not valid for the types of its operands.
_INVALID_OPERANDS = frozenset("cpp." + name for name in (
    "abstract-class", "ambiguous-conversion", "ambiguous-overload", "const-assignment", "deleted-default-constructor",
    "deleted-function", "explicit-constructor", "explicit-copy-list", "incomplete-class", "invalid-array-bound",
    "invalid-array-conversion",
    "invalid-conversion", "invalid-dereference", "invalid-member-access", "invalid-operands",
    "invalid-reference-binding", "invalid-scalar-initializer", "invalid-subscript", "member-access",
    "member-function-use", "narrowing-conversion", "no-matching-function", "no-member", "no-viable-overload", "not-a-class", "not-callable",
    "not-lvalue", "too-many-initializers", "use-of-deleted-function", "void-value"))


def _named(dtype):
    """The positions of the template parameters that a type names."""
    from pcc.frontends.cpp.templates import TypeParameter, ValueParameter, _innermost
    dtype = _innermost(dtype)
    if isinstance(dtype, (TypeParameter, ValueParameter)):
        return {dtype.index}
    if getattr(dtype, "cpp_template_member_type_pattern", False):
        return _named(dtype.owner)
    if getattr(dtype, "cpp_template_id_pattern", False):
        parameter = dtype.symbol.template_parameter
        return set().union(() if parameter is None else (parameter.index,), *map(_named, dtype.arguments))
    return set(getattr(dtype, "named", ()))


def _written_argument(argument, scope):
    """The tokens of a type argument as a program in `scope` writes it, with the numbers of its parameters, or None."""
    if isinstance(getattr(argument, "index", None), int):
        return argument.index,
    if isinstance(argument, str):
        return tuple(argument.split())
    if getattr(argument, "cpp_template_id_pattern", False):
        name = argument.symbol.name
        items = [_written_argument(item, scope) for item in argument.arguments]
        if None in items or scope.lookup(name) is not argument.symbol:
            return None
        written = [name, "<"]
        for index, item in enumerate(items):
            written += (",", *item) if index else item
        return (*written, ">")
    if isinstance(argument, PointerType) and not argument.restricted or (
            isinstance(argument, ReferenceType) and not argument.rvalue):
        inner = _written_argument(argument.pointee if isinstance(argument, PointerType) else argument.referent, scope)
        return None if inner is None else (*inner, "*" if isinstance(argument, PointerType) else "&")
    if isinstance(argument, ConstType):
        inner = _written_argument(argument.base, scope)
        return None if inner is None else (*inner, "const") if isinstance(argument.base, PointerType) else ("const", *inner)
    return None


def _single_brackets(key):
    return [part for item in key for part in ((">", ">") if item == ">>" else (item,))]


def invalid_expression(error):
    """[temp.deduct]/8: whether the tokens form no valid expression, and not a definition instantiated on the way."""
    # [temp.dep.candidate]: lookup at the instantiation can also find no function for the name of a call.
    return ((error.code in _INVALID_OPERANDS or getattr(error, "unfound_call", False))
            and "while instantiating" not in error.message)


class _Retained:
    """Tokens of a signature and the parameters that they can name."""

    cpp_dependent_type = True
    note = "in the signature of a function template"

    def __init__(self, parser, tokens, parameters, scope, operands=()):
        self.parser, self.tokens, self.scope = parser, tuple(tokens), scope
        self.parameters = tuple(parameters)
        # The parameters of the function that a trailing result type can name.
        self.operands = tuple(operands)
        self.serial = retained_serial(scope)
        self.coord = self.tokens[0].coord
        # What expression_abi.py reads from the tokens, and where it looks up their names.
        self.encoding = self.encoding_scope = None
        indices = {parameter.name: parameter.index for parameter in self.parameters if parameter.name}
        positions = {operand.name: index for index, operand in enumerate(self.operands) if operand is not None}
        key, named = [], set()
        for position, token in enumerate(self.tokens):
            index = indices.get(token.value) if token.kind == "ID" else None
            before = self.tokens[position - 1].value if position else ""
            if token.kind == "ID" and token.value in positions and before not in (":", "::", ".", "->"):
                key.append("%" + str(positions[token.value]))
                named |= _named(self.operands[positions[token.value]].dtype)
            elif index is None or before in (":", "::"):
                key.append(token.value)
            else:
                key.append(index)
                named.add(index)
        self.key, self.named = tuple(key), frozenset(named)

    def stands_for(self, arguments, other):
        """Whether the tokens with these arguments, which name parameters of `other`, are its tokens (partial ordering)."""
        key = []
        for position, part in enumerate(self.key):
            if not isinstance(part, int):
                key.append(part)
                continue
            before, after = ((self.key[index] if 0 <= index < len(self.key) else "") for index in (position - 1, position + 1))
            written = _written_argument(arguments[part], other.scope)
            # Only a whole operand keeps its meaning: `const T` for a pointer T is not `const U *`.
            if written is None or len(written) > 1 and written[-1] != ">" and (
                    before not in ("<", ",", "(") or after not in (">", ">>", ",", ")", "*") or written[-1] == after == "&"):
                return False
            key.extend(written)
        return _single_brackets(key) == _single_brackets(other.key)

    def private_name(self):
        """A type name for the symbol of an internal function, unique to the tokens.

        FNV-1a of the key. No other unit can refer to such a symbol, so the
        name does not need the encoding of the expression.
        """
        digest = 0xcbf29ce484222325
        for byte in "\0".join("$" + str(part) if isinstance(part, int) else part for part in self.key).encode():
            digest = ((digest ^ byte) * 0x100000001b3) & 0xffffffffffffffff
        return "pcc_type_" + format(digest, "016x")

    def _parse(self, arguments, parse):
        """What the tokens give for these template arguments, or None while one that they name is unknown."""
        from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
        from pcc.frontends.cpp.templates import VALUE_ARGUMENTS, dependent
        given = [(parameter, argument) for parameter, argument in zip(self.parameters, arguments)
                 if argument is not None]
        if not self.named <= {parameter.index for parameter, _ in given}:
            return None
        if any(parameter.index in self.named and not isinstance(argument, VALUE_ARGUMENTS) and dependent(argument)
               for parameter, argument in given):
            raise CppDiagnostic("cpp.unsupported.class-templates",
                                "this type does not yet accept a dependent template argument", self.coord)
        parser = self.parser
        scope = parameter_scope(self.scope, [parameter for parameter, _ in given], [argument for _, argument in given])
        if self.operands:
            from pcc.frontends.cpp.retained_templates import bind_type
            for operand in self.operands:
                if operand is not None and _named(operand.dtype) <= {parameter.index for parameter, _ in given}:
                    scope.declare(Symbol(operand.name, "value", operand.coord,
                                         dtype=bind_type(parser, operand.dtype, arguments), c_name=operand.name))
        saved = enter(parser, self.tokens, scope, scope, self.serial)
        try:
            result = parse(parser)
            if parser._peek().kind != "EOF":
                raise CppDiagnostic("cpp.unsupported.syntax", "this form in a signature is not implemented",
                                    parser._peek().coord)
            return result
        except CppDiagnostic as error:
            if invalid_expression(error):
                raise SubstitutionFailure(error.code, error.message, error.coord)
            raise noted(error, self.note)
        finally:
            leave(parser, saved)


class RetainedType(_Retained):
    """One type-specifier."""

    cpp_retained_type = True

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self.results = {}  # The type, or why there is none, for each list of the arguments it names.

    def bind(self, arguments):
        """The type for these template arguments, or this type while one that it names is unknown."""
        if self.parser.encoding_signature:
            return self._bind(arguments)
        key = tuple([arguments[index] if index < len(arguments) else None for index in sorted(self.named)])
        known = self.results.get(key)
        if known is None:
            try:
                known = self._bind(arguments)
            except SubstitutionFailure as error:
                if error.code == "cpp.incomplete-class" or not all(map(_settled, key)):
                    raise
                known = error
            self.results[key] = known
        if isinstance(known, SubstitutionFailure):
            raise SubstitutionFailure(known.code, known.message, known.coord)
        return known

    def _bind(self, arguments):
        dtype = self._parse(arguments, lambda parser: parser._type(check_lowering=False))
        return self if dtype is None else dtype


def _settled(argument):
    """Whether no later completion of a class changes what an expression finds in this argument."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.templates import VALUE_ARGUMENTS
    if argument is None or isinstance(argument, VALUE_ARGUMENTS):
        return argument is not None
    dtype = unqualified(argument)
    while pointer_type(dtype) or isinstance(dtype, ReferenceType) or array_type(dtype):
        dtype = unqualified(dtype.pointee if pointer_type(dtype) else dtype.referent if isinstance(dtype, ReferenceType)
                            else dtype.element)
    return not is_class_type(dtype) or dtype.complete


class NonDeducedArgument(_Retained):
    """One type argument of a class partial specialization, as a whole type-id."""

    cpp_retained_type = cpp_nondeduced_argument = True
    note = "in an argument of a partial specialization"

    def bind(self, arguments):
        """The type for these template arguments, or None if they form none ([temp.deduct]/8)."""
        try:
            self._require_members(arguments)
            return self._parse(arguments, lambda parser: parser._template_type_argument(
                partial_pattern=False, class_argument=True, function_type_allowed=True))
        except SubstitutionFailure as error:
            if error.code == "cpp.incomplete-class":
                self.parser.undefined_in_substitution += 1
            return None

    def _require_members(self, arguments):
        """`T::name` needs a class T with that member, whatever uses the name."""
        from pcc.frontends.cpp.template_id_members import _select_member, names_member
        names = {parameter.name: arguments[parameter.index] for parameter in self.parameters if parameter.name}
        values = [token.value for token in self.tokens] + ["", "", ""]
        for index, token in enumerate(self.tokens):
            after = index + (1 if values[index + 1] == "::" else 2)
            if (token.kind != "ID" or token.value not in names or index and values[index - 1] in (":", "::", ".", "->")
                    or values[index + 1] != "::" and values[index + 1:index + 3] != [":", ":"]):
                continue
            member = after + 1 + (values[after + 1] == "template")
            if member >= len(self.tokens) or self.tokens[member].kind != "ID":
                continue
            owner = unqualified(names[token.value])
            if index and values[index - 1] == "typename" and values[member + 1] not in ("<", ":", "::"):
                _select_member(owner, values[member], self.scope, token.coord)
            elif not names_member(owner, values[member], token.coord):
                raise SubstitutionFailure(
                    "cpp.no-member", "'" + token.value + "' has no member '" + values[member] + "'", token.coord)


class RetainedArgument(_Retained):
    """One expression in the argument list of a class template-id."""

    cpp_retained_argument = True

    def value(self, arguments, dtype):
        """The argument for a parameter of type `dtype`."""
        from pcc.frontends.cpp.function_arguments import converted_argument
        from pcc.frontends.cpp.object_arguments import require_operand

        def parse(parser):
            parser.constant_manifest = 1
            from pcc.frontends.cpp.lowered_unit import constant_argument
            expression = constant_argument(parser, parser._expression, self.coord)
            require_operand(parser, expression)
            return converted_argument(expression, dtype, parser.types, self.coord)
        value = self._parse(arguments, parse)
        return self if value is None else value


class RetainedBound(RetainedArgument):
    """The bound of an array in a signature."""

    note = "in an array bound of a signature"

    def extent(self, arguments):
        """The number of elements, or this bound while a parameter that it names is unknown. [temp.deduct]/8: positive."""
        from pcc.frontends.cpp.arrays import make_array_type
        from pcc.frontends.cpp.lowered_unit import constant_argument

        def parse(parser):
            parser.constant_manifest = 1
            bound = constant_argument(parser, parser._expression, self.coord)
            return make_array_type("char", bound, parser.types, self.coord).bound
        extent = self._parse(arguments, parse)
        return self if extent is None else extent


class ConvertedParameter(RetainedArgument):
    """A value parameter as the argument for a parameter of another type.

    [temp.deduct.type]/17: nothing is deduced from it.
    """
    cpp_converted_parameter = True

    def __init__(self, parser, parameter, coord):
        from pcc.frontends.cpp.parser import CppToken
        # The parameters are declared again, outside the scope that declares them here.
        scope = around = parser.scope
        while around is not None:
            if getattr(around.names.get(parameter.name), "template_parameter", None) is parameter:
                scope = around.parent
            around = around.parent
        super().__init__(parser, (CppToken("ID", parameter.name, coord), CppToken("EOF", "", coord)), (parameter,), scope)

    def _parse(self, arguments, parse):
        index = self.parameters[0].index
        return super()._parse(arguments[index:index + 1], parse)


def holds_tokens(dtype):
    """The part of this signature type that has no encoding in a symbol name, or None."""
    from pcc.frontends.cpp.templates import _innermost, retained_bound
    if retained_bound(dtype) is not None:
        return retained_bound(dtype)
    dtype = _innermost(dtype)
    if (getattr(dtype, "cpp_retained_type", False) or getattr(dtype, "cpp_retained_argument", False)
            or getattr(dtype, "cpp_omitted_default", False)):
        return dtype
    if getattr(dtype, "cpp_template_member_type_pattern", False):
        return holds_tokens(dtype.owner)
    if getattr(dtype, "cpp_template_id_pattern", False):
        for argument in dtype.arguments:
            found = holds_tokens(argument)
            if found is not None:
                return found
    return None


def here(parser):
    """Whether the type-specifier at the cursor keeps its tokens."""
    if parser.signature_parameters is None:
        return False
    if parser.encoding_signature:
        # expression_abi.py expands every other type.
        return parser._peek().value == "decltype" and _decltype_names(parser, parser.signature_parameters[0])
    reader = _Reader(parser, parser.signature_parameters[0])
    position = reader.specifier(parser.cursor.position)
    return position is not None and reader.needs_arguments and not reader.class_template_id


def _decltype_names(parser, parameters):
    """Whether the `decltype` at the cursor names one of these parameters, or a function parameter with their types."""
    from pcc.frontends.cpp.retained_templates import attribute_end
    from pcc.frontends.cpp.templates import dependent
    names = {parameter.name for parameter in parameters}
    start = parser.cursor.position
    for token in parser.cursor.tokens[start:attribute_end(parser.cursor.tokens, start)]:
        if token.kind != "ID":
            continue
        symbol = parser.scope.lookup(token.value)
        if token.value in names or getattr(symbol, "signature_operand", None) is not None and dependent(symbol.dtype):
            return True
    return False


def argument_here(parser):
    """The expression argument at the cursor that keeps its tokens, or None."""
    if parser._peek().kind == "ID":
        bound = parser.scope.lookup(parser._peek().value)
        following = parser.cursor.tokens[parser.cursor.position + 1].value
        if bound is not None and bound.kind == "retained-argument" and following in (",", ">", ">>"):
            parser.cursor.take()
            return bound.retained_argument
    if parser.signature_parameters is None and not parser.partial_template_patterns:
        return None
    parameters, scope = (parser.signature_parameters or parser.partial_template_patterns)[:2]
    reader = _Reader(parser, parameters)
    start = parser.cursor.position
    (after, half), _, _ = reader._argument((start, 0))
    if not reader.needs_arguments:
        return None
    end = after if half else after - 1
    argument = _take_argument(parser, start, end, not half)
    kept = RetainedArgument(parser, argument, parameters, scope)
    return _in_encoding(parser, kept, scope)


def bound_here(parser):
    """The array bound at the cursor that is an expression over the parameters, or None. `N` alone can be deduced."""
    parameters, scope, *operands = parser.signature_parameters or parser.partial_template_patterns
    reader = _Reader(parser, parameters)
    start, tokens = parser.cursor.position, parser.cursor.tokens
    end, depth = start, 0
    while tokens[end].kind != "EOF" and (depth or tokens[end].value != "]"):
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(tokens[end].value, 0)
        end += 1
    if end - start < 2 or not any([
            reader._parameter(index) is not None or tokens[index].value in reader.operands
            and tokens[index - 1].value not in (".", "->", ":", "::") for index in range(start, end)]):
        return None
    parser.cursor.position = end
    return _in_encoding(parser, RetainedBound(parser, tokens[start:end], parameters, scope, operands), scope)


def partial_argument_here(parser):
    """The non-deduced type argument at the cursor of a partial specialization, or None.

    [temp.deduct.type]/5: nothing is deduced from `typename T::name` or a
    `decltype`. An alias template names its type-id, which can hold either. A
    class template-id with such an argument is read again argument by argument
    if the others do not give all parameters: `K<typename T::type, n>` gives n.
    """
    patterns = parser.partial_template_patterns
    if not patterns:
        return None
    parameters, scope = patterns
    reader = _Reader(parser, parameters)
    start, tokens = parser.cursor.position, parser.cursor.tokens
    after, _, named = reader._argument((start, 0))
    # The token that ends the argument, which can be a half of `>>`.
    end = after[0] - (0 if after[1] else 1)
    argument = tokens[start:end]
    if not named or parser.partial_template_ids and reader.is_class_template_id(start, after) or not any(
            token.value in ("typename", "decltype") or token.kind == "ID" and tokens[index + 1].value == "<"
            and (_hides_parameters(named_symbol(parser, index))
                 or reader.parameter_id and _drops_argument(named_symbol(parser, index)))
            for index, token in enumerate(argument, start)):
        return None
    return NonDeducedArgument(parser, _take_argument(parser, start, end, not after[1]), parameters, scope)


def _take_argument(parser, start, end, whole):
    """The tokens of an argument. If a `>>` ends it as a `whole`, its first half belongs to them."""
    from pcc.frontends.cpp.parser import CppToken
    tokens = parser.cursor.tokens
    parser.cursor.position = end
    if not whole or tokens[end].value != ">>":
        return tokens[start:end]
    parser.cursor.take_half()
    return [*tokens[start:end], CppToken(tokens[end].kind, ">", tokens[end].coord)]


def _drops_argument(symbol):
    """Whether this alias template does not use an argument, which must still be valid (CWG 1558).

    `C<T>` is no valid type for each C that a template template parameter can stand for.
    """
    if symbol is None or symbol.kind != "alias-template":
        return False
    pattern = symbol.dtype
    names = [parameter.name for parameter in pattern.parameters] + ([pattern.pack_name] if pattern.variadic else [])
    used = {token.value for token in pattern.type_id if token.kind == "ID"}
    return not used.issuperset(names) or any([_drops_argument(pattern.scope.lookup(name)) for name in used])


def _hides_parameters(symbol):
    """Whether this alias template can name a type from which its arguments are not deduced."""
    if symbol is None or symbol.kind != "alias-template":
        return False
    type_id = symbol.dtype.type_id
    return symbol.dtype.names_expression or any([
        token.value in ("typename", "decltype") or token.kind == "ID"
        and _hides_parameters(symbol.dtype.scope.lookup(token.value)) for token in type_id])


def _in_encoding(parser, kept, scope):
    if parser.encoding_signature:
        # Each parameter already stands for its argument in this scope.
        kept.encoding_scope, kept.serial = scope, scope.global_scope().definition_horizon
    return kept


def take(parser, typename):
    """The type-specifier at the cursor. `typename` is the token before it, if any."""
    from pcc.frontends.cpp.parser import CppToken
    parameters, scope, *operands = parser.signature_parameters
    index, half = _Reader(parser, parameters).specifier(parser.cursor.position)
    tokens = list(parser.cursor.tokens[parser.cursor.position:index])
    if typename is not None:
        tokens.insert(0, typename)
    parser.cursor.position = index
    if half:
        tokens.append(CppToken(parser._peek().kind, ">", parser._peek().coord))
        parser.cursor.take_half()
    return _in_encoding(parser, RetainedType(parser, tokens, parameters, scope, operands), scope)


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
        # The function parameters that a trailing result type can name.
        self.operands = {operand.name for operand in (parser.signature_parameters or ())[2:]
                         if operand is not None and _named(operand.dtype)}
        self.needs_arguments = False
        # Whether an argument is a template-id of a template template parameter.
        self.parameter_id = False
        # Whether the last specifier is `C<...>` for a class template C.
        self.class_template_id = False
        self.named_template = None  # The template that the last specifier `C<...>` names.

    def specifier(self, index):
        from pcc.frontends.cpp.parser import _KEYWORDS
        tokens = self.tokens
        self.class_template_id, self.named_template = False, None
        if tokens[index].value == "decltype":
            from pcc.frontends.cpp.retained_templates import attribute_end
            end = attribute_end(tokens, index)
            if (len(self.parser.signature_parameters or ()) > 2 or self.parser.encoding_signature
                    or any(self._parameter(position) is not None for position in range(index, end))):
                self.needs_arguments = True
                return end, 0
        typename = tokens[index].value == "typename"
        index += typename
        parameter, depth, position, unknown = None, 0, (self._separator(index), 0), False
        while True:
            member_template = tokens[position[0]].value == "template"
            index = position[0] + member_template
            if member_template and unknown:
                self.needs_arguments = True  # `C<T>::template X<int>` is a member template of an unknown class.
            token = tokens[index]
            if position[1] or token.kind != "ID" or token.value in _KEYWORDS:
                return None
            if not depth and self._parameter(index) is not None and tokens[index + 1].value != "<":
                parameter = token
            position, depth = (index + 1, 0), depth + 1
            if tokens[index + 1].value == "<" and names_template(self.parser, index):
                position, named = self._list(index + 1)
                unknown = unknown or named
                if parameter is not None or named and self._alias_of_expression(index):
                    self.needs_arguments = True
            following = position[0] if position[1] else self._separator(position[0])
            if following == position[0] or tokens[following].kind != "ID" and tokens[following].value != "template":
                break
            position = following, 0
        if parameter is not None and depth > 2:
            self.needs_arguments = True
        if parameter is None and not typename and position[0] != index + 1:
            symbol = self.named_template = named_symbol(self.parser, index)
            self.class_template_id = (symbol is not None and symbol.kind == "class-template"
                                      and not symbol.dtype.variadic)
        return position

    def is_class_template_id(self, start, after):
        """Whether the argument from `start` to `after` is `C<...>` for a class template C."""
        position = self.specifier(start)
        symbol = None if position is None else self.named_template
        return symbol is not None and symbol.kind == "class-template" and after == (
            (position[0], 1) if self.tokens[position[0]].value == ">>" and not position[1] else (position[0] + 1, 0))

    def _separator(self, index):
        """The index after the `::` at `index`, or `index`."""
        from pcc.frontends.cpp.declarators import separator_at
        if self.tokens[index].value == "::":
            return index + 1
        return index + 2 if separator_at(self.tokens, index) else index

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
        depth, expression, named, type_name = 0, False, False, False
        while True:
            index, half = position
            token = tokens[index]
            value = ">" if half else token.value
            after_type, type_name = type_name, value == "typename" or type_name and (
                token.kind == "ID" or value in (":", "::", "<"))  # [temp.res]/3: the name after `typename` is a type.
            if token.kind == "EOF" or not depth and value in (",", ">", ">>"):
                if expression and named:
                    self.needs_arguments = True
                after = (index, 1) if value == ">>" else (index + (token.kind != "EOF"), 0)
                return after, value != ",", named
            position = index + 1, 0
            if value in ("static_cast", "const_cast", "reinterpret_cast"):
                position, inner = self._list(index + 1)
                named, expression = named or inner, True
                continue
            if value == "<" and names_template(self.parser, index - 1):
                position, inner = self._list(index)
                named = named or inner
                if inner and self._alias_of_expression(index - 1):
                    self.needs_arguments = True
                expression = expression or self._value_of_list(index - 1, position, tokens[first].value)
                continue
            if value in ("(", "["):
                expression = expression or value == "(" and self._parenthesized_value(first, index, after_type)
                depth += 1
            elif value in (")", "]", "}"):
                depth -= 1
            elif value in ("*", "&", "&&"):
                expression = expression or not after_type and self._operand(index - 1, first)
            elif value in _OPERATORS or value in ("<", ">", ">>"):
                expression = True
                depth += value == "{"
            elif self._parameter(index) is not None:
                named = True
                self.parameter_id = self.parameter_id or tokens[index + 1].value == "<"
                if self._separator(index + 1) != index + 1 and tokens[index - 1].value != "typename":
                    expression = True  # [temp.res]/3: `T::name` is a value.
            elif token.kind == "ID" and token.value in self.operands and tokens[index - 1].value not in (
                    ".", "->", ":", "::"):
                named = True

    def _alias_of_expression(self, index):
        """Whether the alias template at `index` gives a type that is formed from an expression."""
        symbol = named_symbol(self.parser, index)
        return symbol is not None and symbol.kind == "alias-template" and (
            symbol.dtype.names_expression or self.parameter_id and _drops_argument(symbol))

    def _value_of_list(self, name, position, first):
        """Whether the template-id that ends at `position` begins an expression."""
        if not position[1] and self._separator(position[0]) != position[0]:
            return first != "typename"
        symbol = named_symbol(self.parser, name)
        return symbol is None or symbol.kind not in ("class-template", "alias-template", "type")

    def _parenthesized_value(self, first, index, after_type):
        tokens = self.tokens
        if index == first:
            return tokens[index + 2].value != ")"  # `(N)` is the parameter itself.
        if tokens[index - 1].kind == "ID" and not after_type and self._operand(index - 1, first):
            return True
        from pcc.frontends.cpp.member_pointers import ahead as member_pointer_ahead
        if tokens[index + 1].value in (")", "*", "&", "&&") or member_pointer_ahead(self.parser, index + 1):
            return False
        with self.parser.cursor.tentative():
            self.parser.cursor.position = index + 1
            return not self.parser._is_type(tokens[index + 1])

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
    parameters = pattern.parameters
    if pattern.variadic and pattern.pack_name:
        from pcc.frontends.cpp.templates import TypeParameter, ValueParameter
        position = len(parameters)
        parameters = (*parameters, TypeParameter(position, pattern.pack_name, pattern.coord) if pattern.pack_type is None
                      else ValueParameter(position, pattern.pack_name, pattern.pack_type, pattern.coord))
    return ahead(parser, index, parameters)
