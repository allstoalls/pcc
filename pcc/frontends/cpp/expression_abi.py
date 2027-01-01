"""Symbol names of signatures that hold an expression over template parameters.

Itanium C++ ABI 5.1.5.3 and 5.1.6. The name of

    template<class T, EnableIf<!IsFloat<T>()> * = nullptr> int f(T);

holds the type of its second parameter, with the alias template replaced by its
type-id and `!IsFloat<T>()` written as an expression in prefix order.

A type that keeps its tokens (retained_types.py) is parsed again here, with each
template parameter standing for itself. That gives a typed pattern whose value
arguments keep their tokens. This module reads those tokens, and the operand of
`decltype`, as a tree of the source operators. The tree is not typed: names that
depend on a parameter are encoded as they are written.

An expression without a dependent operand has another encoding, which names the
function or object that it finds. Only literals, sizes, enumerators, constants
and a call of a function that is not overloaded have it here. Other forms are
diagnosed. The caller gives functions that no other
unit can refer to a private name instead.
"""
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    TYPE_WORDS, ReferenceType, Substitutions, encode_scoped_name, is_enum_type, qualifier_code, unqualified,
)

_BINARY = (
    (("||", "oo"),), (("&&", "aa"),), (("|", "or"),), (("^", "eo"),), (("&", "an"),),
    (("==", "eq"), ("!=", "ne")), (("<", "lt"), (">", "gt"), ("<=", "le"), (">=", "ge")), (("<=>", "ss"),),
    (("<<", "ls"), (">>", "rs")), (("+", "pl"), ("-", "mi")), (("*", "ml"), ("/", "dv"), ("%", "rm")),
)
_UNARY = {"!": "nt", "~": "co", "-": "ng", "+": "ps", "*": "de", "&": "ad"}
_CASTS = {"static_cast": "sc", "const_cast": "cc", "reinterpret_cast": "rc"}


def is_dependent(dtype):
    from pcc.frontends.cpp.templates import dependent
    return dependent(dtype)


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.template-abi", message, coord)


class _Node:
    """One operator, name, type or literal of an expression.

    `dependent`: a template parameter is named somewhere inside.
    `typed`: the type of the value depends on a template parameter.
    """

    def __init__(self, kind, coord, value=None, operands=(), dependent=False, typed=False):
        self.kind, self.coord, self.value, self.operands = kind, coord, value, tuple(operands)
        self.dependent, self.typed = dependent, typed
        self.parenthesized = False
        self.functions = None  # The overload set that this name finds in the template.
        self.dtype = None  # The type of the value where the tokens before a member need not be read for it.
        self.tokens = None  # The indices of the first token of this name and of the one after it.
        self.arity = 2  # The number of arguments in the call of this name, which selects the code of an operator.


def _names_parameter(node):
    """Whether the type or the value of the expression depends on a template parameter, not only on function parameters."""
    if node.typed or node.kind == "member":
        return node.typed or _names_parameter(node.value[0])
    if node.kind in ("operator", "list", "conversion"):
        return any(map(_names_parameter, node.operands))
    return node.dependent and node.kind not in ("operand", "this")


class _ConversionName:
    """The name `operator T` of a conversion function."""

    def __init__(self, dtype):
        self.dtype = dtype


def _operator(code, coord, operands, typed=None):
    return _Node("operator", coord, code, operands, any(operand.dependent for operand in operands),
                 any(operand.typed for operand in operands) if typed is None else typed)


_FOLDS = {"left fold": "fl", "right fold": "fr"}


def _expanded(node, pack):
    """The node for a pack expansion or a fold, of which `node` is the pattern."""
    if pack is None:
        return node
    kind, inner = pack
    node = _expanded(node, inner)
    if kind == "expansion":
        if node.kind == "type":
            from pcc.frontends.cpp.parameter_packs import PackExpansion
            return _type_node(PackExpansion(node.value), node.coord)
        return _operator("sp", node.coord, (node,))
    code = dict([item for level in _BINARY for item in level]).get(kind[1], "cm" if kind[1] == "," else None)
    if kind[0] not in _FOLDS or code is None:
        _unsupported(node.coord, "the symbol name of a signature with this fold expression is not implemented")
    return _operator(_FOLDS[kind[0]] + code, node.coord, (node,))


def _type_node(dtype, coord):
    from pcc.frontends.cpp.templates import dependent
    named = dependent(dtype)
    return _Node("type", coord, dtype, (), named, named)


def _value_type_node(dtype, coord):
    """The type of the value of a cast, as in the names of the reference compiler: no reference, and `int` for `const int`."""
    dtype = dtype.referent if isinstance(dtype, ReferenceType) else dtype
    return _type_node(dtype if is_dependent(dtype) or is_class_type(dtype) else unqualified(dtype), coord)


def signature_scope(kept):
    """The scope in which each name of these tokens stands for what it means in the signature."""
    from pcc.frontends.cpp.retained_class_templates import parameter_scope
    from pcc.frontends.cpp.sema import Symbol
    if kept.encoding_scope is None:
        scope = parameter_scope(kept.scope, kept.parameters, kept.parameters)
        scope.unchecked_access = True  # The declaration has checked it.
        for position, operand in enumerate(kept.operands):
            if operand is not None:
                symbol = Symbol(operand.name, "value", operand.coord, dtype=operand.dtype, c_name=operand.name)
                symbol.signature_operand = position
                scope.declare(symbol)
        kept.encoding_scope = scope
    return kept.encoding_scope


def _read(parser, tokens, scope, parameters, serial, parse, operands=()):
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    saved = enter(parser, tokens, scope, scope, serial)
    try:
        parser.encoding_signature = True
        parser.signature_parameters = tuple(parameters), scope, *operands
        parser.dependent_member_types = parser.function_template_type_patterns = True
        parser.class_array_alias = True
        result = parse(parser)
        if parser._peek().kind != "EOF":
            _unsupported(parser._peek().coord, "the symbol name of this form in a signature is not implemented")
        return result
    finally:
        leave(parser, saved)


def is_decltype(kept):
    return kept.tokens[0].value == "decltype"


def expanded_type(kept):
    """The typed pattern that the tokens of a type-specifier give, for `decltype` the type itself."""
    if is_decltype(kept):
        return kept
    if kept.encoding is None:
        kept.encoding = _read(kept.parser, kept.tokens, signature_scope(kept), kept.parameters, kept.serial,
                              lambda parser: parser._type(check_lowering=False), kept.operands)
    return kept.encoding


def _expression_of(kept):
    if kept.encoding is None:
        tokens = kept.tokens
        if is_decltype(kept):
            from pcc.frontends.cpp.retained_templates import attribute_end
            tokens = tokens[2:-1]  # `(T())` with its parentheses would be a cast to a function type.
            if attribute_end(kept.tokens, 0) != len(kept.tokens):
                _unsupported(kept.coord, "the symbol name of a member type of this decltype is not implemented")
        kept.encoding = _read(kept.parser, tokens, signature_scope(kept), kept.parameters, kept.serial,
                              lambda parser: getattr(_Reader(parser), "comma" if is_decltype(kept) else "conditional")(),
                              kept.operands)
    return kept.encoding


def encode_decltype(kept, substitutions):
    node = _expression_of(kept)
    code = "Dt" if not node.parenthesized and node.kind in ("name", "member", "operand", "parameter") else "DT"
    return code + _encode(node, substitutions) + "E"


def template_level(parser):
    """`name<arguments>` at the cursor, of a member template that is unknown here, as in `typename T::template name<int>`."""
    return _Reader(parser)._level(template=True)


def encode_arguments(arguments, substitutions):
    """The arguments of such a member template."""
    return "I" + "".join([_encode_as_argument(argument, substitutions) for argument in arguments]) + "E"


def encode_argument(kept, substitutions):
    """A value argument of a template-id."""
    return _encode_as_argument(_expression_of(kept), substitutions)


def encode_bound(kept, substitutions):
    """An array bound, which is an expression without the marks of an argument."""
    return _encode(_expression_of(kept), substitutions)


def omitted_argument(omitted, arguments):
    """The default argument that a dependent template-id omits, after `arguments`."""
    from pcc.frontends.cpp.retained_class_templates import parameter_scope
    from pcc.frontends.cpp.retained_types import RetainedArgument
    from pcc.frontends.cpp.templates import TypeParameter, substitute
    parameter = omitted.pattern.parameters[omitted.index]
    default = parameter.retained_default
    if default is None:
        return parameter.default_value or _named_default(omitted.parser, parameter.default_type, arguments)
    scope = parameter_scope(default.scope, default.parameters, arguments)
    named = _dependent_parameters(default.parameters, arguments)
    if isinstance(parameter, TypeParameter):
        from pcc.frontends.cpp.template_defaults import _type_id
        return _read(omitted.parser, default.tokens, scope, named, default.serial,
                     lambda parser: parser._alias_declarator_type(*_type_id(parser)))
    kept = RetainedArgument(omitted.parser, default.tokens, named, scope)
    kept.encoding_scope, kept.serial = scope, default.serial
    return kept


def _named_default(parser, dtype, arguments):
    """A default type in terms of `arguments`, which can name the parameters of a function template."""
    from pcc.frontends.cpp.template_template_parameters import selected, template_id
    from pcc.frontends.cpp.templates import substitute
    if not getattr(dtype, "cpp_template_id_pattern", False):
        return substitute(dtype, arguments)
    written = tuple(argument if getattr(argument, "cpp_omitted_default", False)
                    else _named_default(parser, argument, arguments) for argument in dtype.arguments)
    return template_id(parser, selected(dtype.symbol, arguments), written, dtype.coord)


def _dependent_parameters(parameters, arguments):
    from pcc.frontends.cpp.alias_templates import _dependent
    return [parameter for parameter, argument in zip(parameters, arguments) if _dependent(argument)]


def enter_alias(parser, pattern, arguments, scope):
    """Go on in the type-id of an alias template, whose parameters now stand for `arguments`."""
    from pcc.frontends.cpp.variadic_templates import element_parameters
    parser.encoding_signature = True
    parser.signature_parameters = tuple(
        _dependent_parameters(element_parameters(pattern, len(arguments)), arguments)), scope


def _encode(node, substitutions):
    from pcc.frontends.cpp.template_abi import mangle_template_type
    kind = node.kind
    if kind == "type":
        return mangle_template_type(node.value, substitutions)
    if kind == "literal":
        return "L" + mangle_template_type(node.value[0], substitutions) + node.value[1] + "E"
    if kind == "operator":
        return node.value + "".join([_encode(operand, substitutions) for operand in node.operands])
    if kind == "list":  # an operator with any number of operands
        return node.value + "".join([_encode(operand, substitutions) for operand in node.operands]) + "E"
    if kind == "conversion":  # `T()` or `T(a, b)`
        encoded = [_encode(operand, substitutions) for operand in node.operands]
        return "cv" + encoded[0] + "_" + "".join(encoded[1:]) + "E"
    if kind == "parameter":
        return "T_" if node.value == 0 else "T" + str(node.value - 1) + "_"
    if kind == "operand":
        position, qualifiers = node.value
        nesting = 0 if substitutions is None else substitutions.nesting
        return ("fp" if nesting < 1 else "fL" + str(nesting - 1) + "p") + qualifiers + ("" if position == 0 else str(position - 1)) + "_"
    if kind == "this":
        return "fpT"
    if kind == "object":
        return "L_Z" + encode_scoped_name(*node.value, Substitutions() if substitutions is None else substitutions) + "E"
    if kind == "function":
        from pcc.frontends.cpp.template_abi import mangle_function_argument
        return "L" + mangle_function_argument(node.value, substitutions) + "E"
    if kind == "static-member":
        from pcc.frontends.cpp.members import mangle_data_member
        return "L" + mangle_data_member(*node.value, Substitutions() if substitutions is None else substitutions) + "E"
    if kind == "member":
        owner, arrow, name = node.value
        return ("pt" if arrow else "dt") + _encode(owner, substitutions) + _encode_level(name, substitutions, node.arity)
    if kind == "name":
        return _encode_name(node, substitutions)
    raise AssertionError(kind)


def _encode_as_argument(node, substitutions):
    encoded = _encode(node, substitutions)
    return encoded if node.kind in ("type", "literal", "object", "static-member") else "X" + encoded + "E"


def _encode_level(level, substitutions, arity=2):
    from pcc.frontends.cpp.template_abi import mangle_template_type
    from pcc.frontends.cpp.types import encoded_operator
    name, arguments = level
    if isinstance(name, _ConversionName):
        return "oncv" + mangle_template_type(name.dtype, substitutions)
    code = None if name.isidentifier() else encoded_operator(name, 1 if arity == 1 else 2)
    name = str(len(name)) + name if code is None else "on" + code
    if arguments is None:
        return name
    return name + encode_arguments(arguments, substitutions)


def _encode_name(node, substitutions):
    """<unresolved-name>: the qualifiers as they are written, without a substitution of their own."""
    start, owner, levels = node.value
    last = _encode_level(levels[-1], substitutions, node.arity)
    if owner is not None:
        prefix = _encode(owner, substitutions)
        if len(levels) == 1:
            return "sr" + prefix + last
        return "srN" + prefix + "".join([_encode_level(level, substitutions) for level in levels[:-1]]) + "E" + last
    if len(levels) == 1:
        return start + last
    return start + "sr" + "".join([_encode_level(level, substitutions) for level in levels[:-1]]) + "E" + last


class _Reader:
    """Reads one expression. Nothing is looked up that the encoding does not need."""

    def __init__(self, parser):
        self.parser = parser
        self.angle = False  # Whether `>` ends the template-argument-list around this expression.

    def _next(self, value):
        return self.parser._accept(value)

    def conditional(self):
        condition = self.binary(0)
        token = self._next("?")
        if token is None:
            return condition
        angle, self.angle = self.angle, False
        first = self.conditional()
        self.parser._expect(":")
        self.angle = angle
        second = self.conditional()
        return _operator("qu", token.coord, (condition, first, second), first.typed or second.typed)

    def comma(self):
        left = self.conditional()
        while True:
            token = self._next(",")
            if token is None:
                return left
            right = self.conditional()
            left = _operator("cm", token.coord, (left, right), right.typed)

    def binary(self, level):
        if level == len(_BINARY):
            return self.member_pointer()
        left = self.binary(level + 1)
        while True:
            token = self.parser._peek()
            code = None
            for spelling, name in _BINARY[level]:
                if token.value == spelling and not (self.angle and spelling in (">", ">>")):
                    code = name
            if code is None or "_CONST" in token.kind or "LITERAL" in token.kind:
                return left
            self.parser.cursor.take()
            left = _operator(code, token.coord, (left, self.binary(level + 1)))

    def member_pointer(self):
        from pcc.frontends.cpp.member_pointers import operator_ahead
        left = self.unary()
        while operator_ahead(self.parser):
            token = self.parser.cursor.take()
            self.parser.cursor.take()
            left = _operator("ds" if token.value == "." else "pm", token.coord, (left, self.unary()))
        return left

    def unary(self):
        parser, token = self.parser, self.parser._peek()
        if token.value in _UNARY and token.kind != "CHAR_CONST":
            parser.cursor.take()
            return _operator(_UNARY[token.value], token.coord, (self.unary(),))
        if token.value in ("sizeof", "alignof"):
            return self._size(parser.cursor.take())
        if token.value == "noexcept":
            parser.cursor.take()
            return _operator("nx", token.coord, (self._parentheses(self.conditional),), False)
        if token.value == "new":
            return self._new(parser.cursor.take())
        if token.value == "(":
            dtype = self._parenthesized_type()
            if dtype is not None:
                return self._conversion(dtype, self.unary(), token.coord)
        first = parser.cursor.position
        return self.postfix(self.primary(), first)

    def _new(self, token):
        """Itanium ABI 5.1.6: a scalar new-expression without placement
        arguments. Distinguish default, direct and list initialization."""
        parser, coord = self.parser, token.coord
        if parser._peek().value == "(":
            _unsupported(coord, "placement new in a signature is not implemented")
        dtype = parser._abstract_pointer_type(parser._type(check_lowering=False))
        target = _type_node(dtype, coord)
        opening = parser._peek().value
        if opening == "[":
            _unsupported(coord, "array new in a signature is not implemented")
        if opening not in ("(", "{"):
            return _Node("list", coord, "nw_", (target,), target.dependent, target.typed)
        operands = self._operands(opening, ")" if opening == "(" else "}")
        init = _Node("list", coord, "pi" if opening == "(" else "il", operands,
                     any(item.dependent for item in operands))
        return _operator("nw_", coord, (target, init), target.typed)

    def _parentheses(self, read):
        self.parser._expect("(")
        angle, self.angle = self.angle, False
        pack = self.parser._peek().pack
        result = read() if pack is None else _expanded(read(), pack)
        self.angle = angle
        self.parser._expect(")")
        return result

    def _type_id(self):
        parser = self.parser
        dtype = parser._type(check_lowering=False)
        return parser._alias_declarator_type(parser._type_declarator().parse_abstract(), dtype)

    def _parenthesized_type(self):
        """The type-id of a C-style cast or `sizeof`, which starts at `(`, or None."""
        parser = self.parser
        if parser._peek().value != "(":
            return None
        with parser.cursor.tentative():
            parser.cursor.take()
            if not self._names_type():
                return None
            try:
                self._type_id()
            except CppDiagnostic:
                return None  # `(int(t.f()))` holds an expression, [dcl.ambig.res].
            if parser._peek().value != ")":
                return None
        return self._parentheses(self._type_id)

    @staticmethod
    def _conversion(dtype, operand, coord):
        target = _value_type_node(dtype, coord)
        return _operator("cv", coord, (target, operand), target.typed)

    def _size(self, token):
        from pcc.frontends.c.c_abi_layout import c_size_type_name
        from pcc.frontends.cpp.size_queries import object_layout
        if self._next("..."):
            return _operator("sZ", token.coord, (self._parentheses(self._pack),), False)
        dtype = self._parenthesized_type()
        if dtype is None:
            operand = self.unary()
            if not operand.dependent:
                _unsupported(token.coord, "the symbol name of a signature with the size of this expression "
                                          "is not implemented")
            return _operator("sz" if token.value == "sizeof" else "az", token.coord, (operand,), False)
        target = _type_node(dtype, token.coord)
        if target.dependent:
            return _operator("st" if token.value == "sizeof" else "at", token.coord, (target,), False)
        layout = object_layout(dtype, self.parser.types, token.coord)
        value = layout.size if token.value == "sizeof" else layout.alignment
        return _Node("literal", token.coord, (c_size_type_name(self.parser.types.target_triple), str(value)))

    def _pack(self):
        """The operand of `sizeof...`: a template parameter or a function parameter."""
        name = self.parser._identifier()
        symbol = self.parser.scope.lookup(name.value)
        if symbol.kind == "template-type":  # Its name here is no substitution candidate.
            return _Node("parameter", name.coord, symbol.dtype.index, (), True)
        return self._unqualified(symbol, (name.value, None), name.coord)

    def primary(self):
        parser, token = self.parser, self.parser._peek()
        if token.value == "(":
            node = self._parentheses(self.comma)
            node.parenthesized = True
            return node
        if token.kind.startswith("INT_CONST_") or token.kind == "CHAR_CONST" or token.value in ("true", "false"):
            literal = parser._primary()
            return _Node("literal", token.coord, (literal.dtype, str(literal.constant_fact.value)))
        if token.value == "nullptr":
            parser.cursor.take()
            return _Node("literal", token.coord, ("nullptr", ""))
        if token.value in _CASTS:
            parser.cursor.take()
            parser._expect("<")
            target = _value_type_node(self._type_id(), token.coord)
            parser._expect(">")
            return _operator(_CASTS[token.value], token.coord, (target, self._parentheses(self.comma)),
                             target.typed)
        dtype = self._converted_type()
        if dtype is not None:
            return self._functional_cast(_type_node(dtype, token.coord), token.coord)
        if token.kind == "ID" or token.value in (":", "::"):
            return self._name()
        _unsupported(token.coord, "the symbol name of a signature with this expression is not implemented")

    def _converted_type(self):
        """The type before `(` or `{` of a functional cast, or None."""
        parser = self.parser
        if not self._names_type():
            return None
        with parser.cursor.tentative() as attempt:
            dtype = parser._type(check_lowering=False)
            if parser._peek().value not in ("(", "{"):
                return None
            attempt.keep()
        return dtype

    def _names_type(self):
        """Whether a type starts at the cursor. [temp.res]/3: `T::name` without `typename` is a value."""
        parser, token = self.parser, self.parser._peek()
        if token.value in ("typename", "decltype") or token.value in TYPE_WORDS:  # `bool` is an identifier in C.
            return True
        if token.kind != "ID" and token.value not in (":", "::"):
            return parser._is_type(token)
        with parser.cursor.tentative():
            symbol = None if self._separator() else parser.scope.lookup(parser._peek().value)
            scope = parser.scope.global_scope()
            while parser._peek().kind == "ID":
                if symbol is None:
                    symbol = scope.lookup_qualified(parser._peek().value, token.coord)
                if symbol is None:
                    return False
                self._skip_level()
                if not self._separator():
                    return symbol.kind in ("type", "template-type", "class-template", "alias-template")
                if symbol.kind not in ("namespace", "namespace-alias"):
                    break
                scope, symbol = symbol.namespace_scope, None
            else:
                return False
            if symbol.kind == "type" and self._names_member_template(symbol.dtype):
                return False
        if symbol.kind != "type" or is_dependent(symbol.dtype):
            return False
        return parser._is_type(token)

    def _names_member_template(self, dtype):
        """Whether `C<T>::name` with a member template C of the class `dtype` is ahead, which names a value."""
        from pcc.frontends.cpp.inheritance import find_member
        while is_class_type(unqualified(dtype)) and self.parser._peek().kind == "ID":
            symbol = find_member(unqualified(dtype), self.parser._peek().value)[0]
            self._skip_level()
            if symbol is None or not self._separator():
                return False
            if symbol.kind != "type":
                return symbol.kind in ("class-template", "alias-template")
            dtype = symbol.dtype
        return False

    def _skip_level(self):
        from pcc.frontends.cpp.retained_types import arguments_end
        parser = self.parser
        parser.cursor.take()
        if parser._peek().value == "<":
            parser.cursor.position = arguments_end(parser, parser.cursor.position, ())

    def _functional_cast(self, target, coord):
        parser = self.parser
        braces = parser._peek().value == "{"
        operands = self._operands("{" if braces else "(", "}" if braces else ")")
        if not braces and len(operands) == 1:
            node = self._conversion(target.value, operands[0], coord)
        else:
            node = _Node("list" if braces else "conversion", coord, "tl" if braces else None, (target, *operands),
                         any([item.dependent for item in (target, *operands)]), target.dependent)
        node.dtype = target.value
        return node

    def _operands(self, opening, closing):
        parser, operands = self.parser, []
        parser._expect(opening)
        angle, self.angle = self.angle, False
        while parser._peek().value != closing:
            pack = parser._peek().pack
            operands.append(_expanded(self.conditional(), pack))
            if self._next(",") is None:
                break
        self.angle = angle
        parser._expect(closing)
        return operands

    def postfix(self, node, first):
        """The calls, members and elements of `node`, which starts at the token `first`."""
        from pcc.frontends.cpp.member_pointers import operator_ahead
        while True:
            token = self.parser._peek()
            if token.value == "(":
                node = self._call(node, token.coord)
            elif token.value in (".", "->") and not operator_ahead(self.parser):
                owner = None if node.typed else self._class_before(node, first, token)
                node = self._member(node, owner, self.parser.cursor.take())
            elif token.value == "[":
                self.parser.cursor.take()
                angle, self.angle = self.angle, False
                index = self.conditional()
                self.angle = angle
                self.parser._expect("]")
                node = _operator("ix", token.coord, (node, index))
            else:
                if node.kind == "name" and not node.dependent and not (  # `(name)(arguments)`
                        token.value == ")" and self.parser.cursor.tokens[self.parser.cursor.position + 1].value == "("):
                    _unsupported(node.coord, "the symbol name of a signature with this name is not implemented")
                return node

    def _member(self, node, owner, token):
        """A member of `node`, whose class is `owner` unless it depends on a template parameter."""
        from pcc.frontends.cpp.inheritance import find_member
        self._next("template")
        if owner is None:
            return _Node("member", token.coord, (node, token.value == "->", self._level()), (), True, True)
        symbol = find_member(owner, self.parser._peek().value)[0]
        functions = symbol if symbol is not None and symbol.kind == "function" else None
        level = self._level(functions is not None and any([
            function.template_parameters for function in functions.overloads]))
        named = any([argument.dependent for argument in level[1] or ()])
        found = _Node("member", token.coord, (node, token.value == "->", level), (), node.dependent or named, named)
        found.functions = functions
        if functions is None and symbol is not None and node.dtype is not None:
            found.dtype = symbol.dtype
        return found

    def _class_before(self, node, first, token):
        """The class whose member `token` selects in the value of `node`, which starts at the token `first`."""
        from pcc.frontends.cpp.classes import require_complete
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        if token.value == "." and node.dtype is not None and is_class_type(unqualified(node.dtype)):
            require_complete(unqualified(node.dtype), token.coord)
            return unqualified(node.dtype)
        if _names_parameter(node):
            _unsupported(token.coord, "the symbol name of a signature with this member is not implemented")
        parser, scope = self.parser, self.parser.scope
        end = parser.cursor.position
        tokens, member = parser.cursor.tokens[first:end], parser.cursor.tokens[end + 1:end + 2]
        saved = enter(parser, tokens, scope, scope, scope.global_scope().definition_horizon)
        parser.unevaluated_depth += 1
        try:
            expression = parser._expression()
            if token.value == "->" and is_class_type(expression.dtype):
                from pcc.frontends.cpp.operators import arrow_receiver
                expression = arrow_receiver(parser, expression, token.coord)
            owner = unqualified(expression.dtype)
            if token.value == "->":
                owner = unqualified(getattr(owner, "pointee", owner))
        finally:
            parser.unevaluated_depth -= 1
            leave(parser, saved)
        if not is_class_type(owner):
            _unsupported(member[0].coord, "the symbol name of a signature with this member is not implemented")
        return owner

    def _call(self, node, coord):
        operands = self._operands("(", ")")
        found = self._resolved(node, operands)
        if found is not None:
            return _Node("list", coord, "cl", (found, *operands), any(operand.dependent for operand in operands))
        bound = node.dependent and node.value in ("ds", "pm")  # `(object.*pointer)(arguments)`
        qualified = node.kind == "name" and (bool(node.value[0]) or len(node.value[2]) > 1)
        typed = any([operand.typed for operand in operands])
        known = node.kind == "member" and not node.typed and not typed
        if known:  # Overload resolution has found the function, whose default arguments belong to the call.
            known = node.functions is not None and not any([
                len(function.parameters) > len(operands) for function in node.functions.overloads])
        if not bound and (node.kind == "name" and node.parenthesized and not qualified
                          or not (known or node.dependent and node.kind != "member" or node.typed or typed)):
            _unsupported(coord, "the symbol name of a signature with this call is not implemented")
        node.arity = len(operands)
        if known:
            return _Node("list", coord, "cl", (node, *operands), any([item.dependent for item in (node, *operands)]))
        return _Node("list", coord, "cl", (node, *operands), True, True)

    def _resolved(self, node, operands):
        """The function that a call has already found in the template, or None.

        A call with operands of known types has selected it. A name that no
        argument-dependent lookup completes finds the only function of the set.
        """
        group = node.functions
        if group is None or node.dependent or node.kind == "member":
            return None
        unknown = any([operand.typed for operand in operands])
        completed = node.parenthesized or bool(node.value[0]) or len(node.value[2]) > 1
        if len(group.overloads) == 1 and (completed or not unknown):
            function = group.overloads[0]
            if not function.template_parameters:
                member = getattr(function, "class_owner", None) is not None
                return None if member and not getattr(function, "method_static", False) else (
                    _Node("function", node.coord, function))
        if any(map(_names_parameter, operands)):
            return None
        selected = self._selected(node)
        return None if selected is None else _Node("function", node.coord, selected)

    def _selected(self, node):
        """The function that overload resolution selects for the call before the cursor, which names no parameter."""
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        parser = self.parser
        first, last = node.tokens
        tokens = parser.cursor.tokens[first:parser.cursor.position]
        name = [token.coord for token in tokens[:last - first]]
        scope, calls = parser.scope, []
        saved = enter(parser, tokens, scope, scope, scope.global_scope().definition_horizon)
        parser.unevaluated_depth += 1
        recorded, parser.selected_calls = parser.selected_calls, calls
        try:
            parser._expression()
        finally:
            parser.selected_calls = recorded
            parser.unevaluated_depth -= 1
            leave(parser, saved)
        return next((function for coord, function in reversed(calls) if coord in name), None)

    def _separator(self):
        parser = self.parser
        if parser._accept("::") is not None:
            return True
        if parser._peek().value == ":" and parser.cursor.tokens[parser.cursor.position + 1].value == ":":
            parser.cursor.take()
            parser.cursor.take()
            return True
        return False

    def _level(self, template=False):
        """An identifier or an operator function name, and its template arguments, if it has any.

        `template`: this is known to be the name of a member template.
        """
        from pcc.frontends.cpp.conversion_functions import named_ahead
        from pcc.frontends.cpp.operators import declaration_name
        from pcc.frontends.cpp.template_defaults import names_template
        parser = self.parser
        if named_ahead(parser):
            parser.cursor.take()
            return _ConversionName(parser._abstract_pointer_type(parser._type(check_lowering=False))), None
        name = declaration_name(parser)
        if name.value.startswith("operator "):
            _unsupported(name.coord, "the symbol name of a signature with an allocation function is not implemented")
        if parser._peek().value != "<" or (
                name.kind == "ID" and not template and not names_template(parser, parser.cursor.position - 1)):
            return name.value, None
        parser.cursor.take()
        arguments = []
        if parser._accept(">") is not None:
            return name.value, ()
        while True:
            arguments.append(self._argument())
            if parser._template_arguments_end():
                return name.value, tuple(arguments)

    def _argument(self):
        parser = self.parser
        coord, pack = parser._peek().coord, parser._peek().pack
        if self._names_type():
            with parser.cursor.tentative():
                self._type_id()
                is_type = parser._peek().value in (",", ">", ">>")
            if is_type:
                return _expanded(_type_node(self._type_id(), coord), pack)
        angle, self.angle = self.angle, True
        node = self.conditional()
        self.angle = angle
        return _expanded(node, pack)

    def _name(self):
        parser, token = self.parser, self.parser._peek()
        first = parser.cursor.position
        start = "gs" if self._separator() else ""
        symbols, levels = [], []
        while True:
            self._next("template")
            if parser._peek().kind != "ID" and parser._peek().value != "operator":
                _unsupported(token.coord, "the symbol name of a signature with this name is not implemented")
            levels.append(self._level())
            if len(levels) == 1 and not start:
                symbols.append(parser.scope.lookup(levels[0][0]))
            else:
                symbols.append(self._qualified_symbol(levels[-1][0], symbols, token.coord))
            last = parser.cursor.position
            if not self._separator():
                break
            owner = parser.cursor.tokens[first:last]
        if len(levels) == 1:
            node = self._unqualified(symbols[0], levels[0], token.coord) if not start else None
            if node is not None:
                return node
            node = self._function_name(symbols[0], start, levels, token.coord)
            node.tokens = first, last
            return node
        if any(symbol is not None and symbol.kind not in ("namespace", "namespace-alias") for symbol in symbols[:-1]):
            node = self._member_of_type(symbols, start, levels, owner, token.coord)
            node.tokens = first, last
            return node
        node = self._function_name(symbols[-1], start, levels, token.coord)
        node.tokens = first, last
        return node

    def _qualified_symbol(self, name, symbols, coord):
        """What a name after `::` finds in a namespace. Only an enumeration's other members are looked up."""
        if not symbols:
            return self.parser.scope.global_scope().lookup_qualified(name, coord)
        before = symbols[-1]
        if before is not None and before.kind in ("namespace", "namespace-alias"):
            return before.namespace_scope.lookup_qualified(name, coord)
        if before is not None and before.kind == "type" and is_enum_type(before.dtype):
            return unqualified(before.dtype).scope.lookup_qualified(name, coord)
        return None

    def _unqualified(self, symbol, level, coord):
        """A name that is not the name of a function, or None."""
        from pcc.frontends.cpp.templates import dependent
        if symbol is None or symbol.kind in ("function", "variable-template"):
            return None
        position = getattr(symbol, "signature_operand", None)
        if position is not None:
            named = dependent(symbol.dtype)
            return _Node("operand", coord, (position, qualifier_code(symbol.dtype)), (), True, named)
        if symbol.kind == "template-value":
            return _Node("parameter", coord, symbol.template_parameter.index, (), True, dependent(symbol.dtype))
        if symbol.kind == "retained-argument":
            return _expression_of(symbol.retained_argument)
        if symbol.kind == "member" and level[1] is None:
            # [class.mfct.non-static]/3: the name means `(*this).name`.
            return _Node("member", coord, (_operator("de", coord, (_Node("this", coord),)), False, level))
        return self._constant(symbol, coord)

    def _constant(self, symbol, coord):
        """An enumerator, a constant argument or an object of a namespace."""
        fact = getattr(symbol, "constant_fact", None)
        if symbol.kind in ("enumerator", "template-constant") and fact is not None and fact.value is not None:
            value = int(fact.value)
            return _Node("literal", coord, (unqualified(symbol.dtype), "n" + str(-value) if value < 0 else str(value)))
        if (symbol.kind == "value" and symbol.owner is not None
                and symbol.owner.kind in ("namespace", "global") and getattr(symbol, "class_owner", None) is None):
            return _Node("object", coord, (symbol.owner.namespace_path(), ("L" if symbol.internal_linkage else "")
                                           + str(len(symbol.name)) + symbol.name))
        _unsupported(coord, "the symbol name of a signature with '" + symbol.name + "' is not implemented")

    def _function_name(self, symbol, start, levels, coord):
        if symbol is not None and symbol.kind not in ("function", "variable-template"):
            return self._constant(symbol, coord)
        arguments = levels[-1][1] or ()
        named = any(argument.dependent for argument in arguments)
        node = _Node("name", coord, (start, None, levels), (), named, named)
        if symbol is not None and symbol.kind == "function":
            node.functions = symbol
        return node

    def _static_member(self, owner, start, levels, coord):
        """The constant or the functions that `C::name` finds in the class that the tokens `owner` name."""
        from pcc.frontends.cpp.classes import require_complete
        from pcc.frontends.cpp.inheritance import find_member
        parser, name = self.parser, levels[-1][0]
        dtype = unqualified(_read(parser, owner, parser.scope, parser.signature_parameters[0],
                                  parser.scope.global_scope().definition_horizon,
                                  lambda reader: reader._type(check_lowering=False)))
        if is_class_type(dtype) and not is_dependent(dtype):
            require_complete(dtype, coord)
            symbol, declaring = find_member(dtype, name)
            if symbol is not None and symbol.kind == "enumerator":
                return self._constant(symbol, coord)
            if symbol is not None and (getattr(symbol, "static_data_member", False)
                                       or getattr(symbol, "template_static_constant", False)):
                return _Node("static-member", coord, (declaring, name))
            if symbol is not None and symbol.kind == "function":
                return self._function_name(symbol, start, levels, coord)
        _unsupported(coord, "the symbol name of a signature with a member of this class is not implemented")

    def _member_of_type(self, symbols, start, levels, owner, coord):
        """`T::name`, or `C<T>::name` for a class or alias template."""
        from pcc.frontends.cpp.templates import TypeParameter
        first = symbols[0]
        if first is not None and first.kind in ("template-type", "type") and not start:
            dtype = unqualified(first.dtype)
            if isinstance(dtype, TypeParameter):
                return _Node("name", coord, (start, _type_node(dtype, coord), levels[1:]), (), True, True)
            if getattr(dtype, "cpp_template_id_pattern", False):
                # An alias template's parameter stands for this template-id.
                arguments = tuple([_type_node(argument, coord) for argument in dtype.arguments])
                return _Node("name", coord, (start, None, ((dtype.name, arguments), *levels[1:])), (), True, True)
        if symbols[-1] is not None and symbols[-1].kind == "enumerator":
            return self._constant(symbols[-1], coord)
        if not any(argument.dependent for _, arguments in levels[:-1] for argument in arguments or ()):
            return self._static_member(owner, start, levels, coord)
        return _Node("name", coord, (start, None, levels), (), True, True)
