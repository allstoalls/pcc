"""Pack expansions of a function template, written out for a known number of elements.

N4659 [temp.variadic], [expr.prim.fold], [expr.sizeof]/5. With two elements

    template<class T, class... A> T make(A &&... a) { return T(std::forward<A>(a)...); }

becomes a template without a pack, whose tokens this module produces:

    template<class T, class A0, class A1> T make(A0 &&a0, A1 &&a1)
    { return T(std::forward<A0>(a0), std::forward<A1>(a1)); }

The names of the elements are reserved ones, so no declaration can hide them.
Every other token stays the same, with its position in the source.

The symbol name of a specialization holds the signature with its expansions, not
with their elements. The tokens that expression_abi.py encodes come from a
signature with one element, where the first token of an expansion is marked.
"""
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic

_OPENING = {"(": ")", "[": "]", "{": "}"}
_CASTS = frozenset(("static_cast", "const_cast", "reinterpret_cast", "dynamic_cast", "template"))
_FOLDS = frozenset("+ - * / % ^ & | = < > << >> += -= *= /= %= ^= &= |= <<= >>= == != <= >= && || , .* ->*".split())
_NO_DECLARATION = frozenset(("return", "throw", "new", "else", "do", "case", "goto", "delete", "co_return", "co_yield"))


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.variadic-templates", message, coord)


def element_name(pack, index):
    return "__pcc_pack_" + pack + "_" + str(index)


class Group:
    """The items between two brackets. `<` and `>` are brackets of a template-id only."""

    def __init__(self, opening, items, closing):
        self.opening, self.items, self.closing = opening, items, closing

    @property
    def kind(self):
        return self.opening.value


class _Reader:
    """Groups the tokens of a declaration by their brackets."""

    def __init__(self, parser, tokens):
        from pcc.frontends.cpp.parser import CppToken
        self.parser, self.tokens, self.make = parser, tokens, CppToken
        self.index, self.half = 0, False

    def read(self, closing=None):
        items, tokens = [], self.tokens
        while self.index < len(tokens):
            token = tokens[self.index]
            if closing == ">" and token.value == ">>":
                # [temp.names]/3: it ends two lists.
                self.index += self.half
                self.half = not self.half
                return items, self.make(">", ">", token.coord)
            self.index += 1
            if self.half and token.value == ">>":
                token, self.half = self.make(">", ">", token.coord), False
            if token.value == closing:
                return items, token
            if token.value in _OPENING:
                nested, end = self.read(_OPENING[token.value])
                if end is None:
                    return items, None
                items.append(Group(token, nested, end))
            elif token.value in (")", "]", "}") or closing == ">" and token.value == ";":
                return items, None  # The `<` before was an operator.
            elif token.value == "<" and self._names_template(self.index - 1):
                items.append(self._arguments(token))
            else:
                items.append(token)
        return items, None

    def _arguments(self, token):
        start = self.index
        nested, end = self.read(">")
        if end is not None:
            return Group(token, nested, end)
        self.index, self.half = start, False
        return token

    def _names_template(self, index):
        from pcc.frontends.cpp.template_defaults import named_symbol, names_template
        before = self.tokens[index - 1]
        if before.value in _CASTS:
            return True
        if before.kind != "ID":
            return False
        if names_template(self.parser, index - 1):
            return True
        # A name that is not declared here, such as a member of a dependent type.
        return named_symbol(self.parser, index - 1) is None and self._expands(index)

    def _expands(self, index):
        """Whether an expansion ends directly before the `>` that could match the `<` at `index`."""
        depth = 0
        for token, following in zip(self.tokens[index:], self.tokens[index + 1:]):
            if token.value in (";", "{", "}"):
                return False
            depth += {"(": 1, ")": -1}.get(token.value, 0)
            if depth < 0:
                return False
            if not depth and token.value == "..." and following.value in (">", ">>"):
                return True
        return False


def read(parser, tokens):
    """The items of the whole token list, with the cursor of `parser` on the same tokens."""
    items, end = _Reader(parser, tokens).read()
    if end is not None:
        raise CppDiagnostic("cpp.unsupported.syntax", "unbalanced brackets in a template", end.coord)
    return items


def tokens_of(items):
    for item in items:
        if isinstance(item, Group):
            yield item.opening
            yield from tokens_of(item.items)
            yield item.closing
        else:
            yield item


def clauses(items, separators=(",",)):
    """The items between the separators, as pairs of the clause and the separator after it."""
    found, start = [], 0
    for index, item in enumerate(items):
        if not isinstance(item, Group) and item.value in separators:
            found.append((items[start:index], item))
            start = index + 1
    found.append((items[start:], None))
    return found


def _value(item):
    return None if isinstance(item, Group) else item.value


def _ellipsis(items):
    return [index for index, item in enumerate(items)
            if _value(item) == "..." and (not index or _value(items[index - 1]) != "sizeof")]


class Expansion:
    """Writes the items of one template with `count` elements in its pack.

    With `encoding`, for the symbol name: the one element stands for the expansion.
    """

    def __init__(self, parser, count, encoding=False):
        self.parser, self.count, self.encoding = parser, count, encoding
        # The template parameter pack and the function parameter packs, each with whether it names types.
        self.packs = {}
        # The number of template parameters before the pack, and of function parameters that are no pack.
        self.fixed = self.others = 0
        self.position = None  # That of the function parameter pack.
        self.parameters = None  # The group of the function's parameters.
        self.placeholder = False  # Whether the one template parameter stands for an empty list.

    def write(self, header, parameters, rest):
        """The tokens of the declaration, with every expansion written out."""
        self.parameters = parameters
        tokens = self._header(header) + self._list(rest, "{", False)
        for name, token in self._names(tokens):
            raise CppDiagnostic("cpp.invalid-pack", "the parameter pack '" + name + "' is not expanded here", token.coord)
        return tokens

    def _header(self, group):
        """The template parameters: `class... A` declares the pack."""
        written = []
        for index, (clause, _) in enumerate(clauses(group.items)):
            at = _ellipsis(clause)
            if at and at[0] + 2 >= len(clause):
                if self.packs:
                    unsupported(clause[at[0]].coord, "a function template with two packs is not implemented")
                name = clause[at[0] + 1].value if len(clause) == at[0] + 2 else ""
                kind = [_value(item) for item in clause[:at[0]]]
                self.packs[name] = kind in (["class"], ["typename"])
                self.fixed = index
                written += [self._declared(clause[:at[0]], name, element) for element in range(self.count)]
            else:
                written.append(self._list(clause, "<", True))
        if not written:
            # `template<>` would start an explicit specialization.
            self.placeholder = True
            written = [[self._token(token.kind, token.value, group.opening.coord)
                        for token in self.parser._tokenize("class = void", "") if token.kind != "EOF"]]
        return [group.opening, *_joined(written), group.closing]

    def _token(self, kind, value, coord):
        from pcc.frontends.cpp.parser import CppToken
        return CppToken(kind, value, coord)

    def _declared(self, pattern, name, index):
        tokens = self._renamed(self._list(pattern, "<", True), index)
        return [*tokens, self._token("ID", element_name(name, index), pattern[-1].coord)]

    def _names(self, tokens):
        """The packs that these tokens name, and where."""
        for index, token in enumerate(tokens):
            if token.kind != "ID" or token.value not in self.packs:
                continue
            before = tokens[index - 1].value if index else ""
            if before in (".", "->", "::") or before == ":" and index > 1 and tokens[index - 2].value == ":":
                continue
            yield token.value, token

    def _renamed(self, tokens, index):
        found = {id(token) for _, token in self._names(tokens)}
        return [self._token(token.kind, element_name(token.value, index), token.coord) if id(token) in found
                else token for token in tokens]

    def _list(self, items, kind, typed):
        """`kind` is the bracket around the items. With `typed`, `T &&...` is a type."""
        if kind == "(":
            folded = self._fold(items, typed)
            if folded is not None:
                return folded
        written = []
        for clause, separator in clauses(items, (",", ";")):
            copies = self._clause(clause, kind, typed)
            if kind == "parameters" and clause:
                self._place(copies, clause)
            if copies is None:
                copies = [self._plain(clause, kind, typed)]
            elif not copies:  # The expansion of an empty pack goes with a comma.
                if separator is not None and separator.value == ",":
                    continue
                if written and written[-1].value == ",":
                    written.pop()
            written += _joined(copies)
            if separator is not None:
                written.append(separator)
        return written

    def _place(self, copies, clause):
        """Record the positions of the function parameters that this clause gives."""
        if copies is None:
            self.others += 1
            for item in clause:
                if isinstance(item, Group) and item.opening.value == "(" and any(
                        [_value(item.items[at - 1]) in ("*", "&", "&&") for at in _ellipsis(item.items) if at]):
                    unsupported(item.opening.coord, "this declarator of a function parameter pack is not implemented")
        elif self.position is not None:
            unsupported(next(tokens_of(clause)).coord,
                        "two function parameter packs of one function are not implemented")
        else:
            self.position = self.others

    def _clause(self, clause, kind, typed):
        """The copies of a clause that expands a pack, or None for any other one."""
        at = _ellipsis(clause)
        if not at or at[0] == 0:
            return None  # `...` alone is a parameter list or a handler that takes anything.
        pattern, after = self._list(clause[:at[0]], "", typed), clause[at[0] + 1:]
        names = [name for name, _ in self._names(pattern)]
        if not names:
            return None
        coord = clause[at[0]].coord
        if len(at) > 1 or len(after) > 1 or after and getattr(after[0], "kind", None) != "ID":
            unsupported(coord, "this pack expansion is not implemented")
        copies = [self._renamed(pattern, index) for index in range(self.count)]
        if after:  # The names of function parameters.
            self.packs[after[0].value] = False
            return [[*copy, self._token("ID", element_name(after[0].value, index), coord)]
                    for index, copy in enumerate(copies)]
        if self.encoding and kind != "parameters":
            for copy in copies:
                self._mark(copy, "expansion")
        return copies

    def _mark(self, tokens, value):
        """Tell expression_abi.py what the expression or type that starts here stands for."""
        first = self._token(tokens[0].kind, tokens[0].value, tokens[0].coord)
        first.pack = (value, tokens[0].pack)
        tokens[0] = first

    def _plain(self, items, kind, typed):
        written, index = [], 0
        while index < len(items):
            item = items[index]
            if _value(item) == "sizeof" and index + 2 < len(items) and _value(items[index + 1]) == "...":
                operand = items[index + 2]
                name = operand.items[0].value if isinstance(operand, Group) and len(operand.items) == 1 else None
                if name in self.packs:
                    if self.encoding:
                        written += [item, items[index + 1], operand.opening, *self._renamed(operand.items, 0),
                                    operand.closing]
                    else:
                        written.append(self._size(item.coord))
                    index += 3
                    continue
            if isinstance(item, Group):
                inner = "parameters" if item is self.parameters else item.kind
                nested = self._list(item.items, inner, item is self.parameters or item.kind == "<" and typed)
                if (item.items and not nested and item.kind == "(" and kind == "{" and item is not self.parameters
                        and _declares(items, index)):
                    # [dcl.init]/11: `T x(a...)` without elements is an object, not a function.
                    written += [self._token("{", "{", item.opening.coord), self._token("}", "}", item.closing.coord)]
                else:
                    written += [item.opening, *nested, item.closing]
            else:
                written.append(item)
            index += 1
        return written

    def _size(self, coord):
        """`sizeof...(A)`, a constant of type std::size_t."""
        suffix = {"unsigned long": "UL", "unsigned long long": "ULL", "unsigned": "U", "unsigned int": "U"}[
            c_size_type_name(self.parser.types.target_triple)]
        token, *_ = self.parser._tokenize(str(self.count) + suffix, "")
        return self._token(token.kind, token.value, coord)

    def _fold(self, items, typed):
        """[expr.prim.fold]: the parenthesized expression without its parentheses, or None."""
        at = _ellipsis(items)
        if len(at) != 1 or typed or len(items) < 3:
            return None
        at, coord = at[0], items[at[0]].coord
        before, after = items[:at], items[at + 1:]
        operators = [_value(side) for side in before[-1:] + after[:1]]
        if not all([operator in _FOLDS for operator in operators]):
            return None
        if not after and operators[0] in ("&", "&&", "*") and self._is_type(before[-2]):
            return None
        operator = before[-1] if before else after[0]
        first, last = self._list(before[:-1], "", typed), self._list(after[1:], "", typed)
        right = any(self._names(first))
        if not right and not any(self._names(last)):
            return None
        pattern, start = (first, last) if right else (last, first)
        operands = [self._renamed(pattern, index) for index in range(self.count)]
        if self.encoding:
            self._mark(operands[0], ("binary fold" if start else "right fold" if right else "left fold", operator.value))
            return operands[0]
        if start:
            operands = [*operands, start] if right else [start, *operands]
        if not operands:
            return self._empty_fold(operator, coord)
        opening, closing = self._token("(", "(", coord), self._token(")", ")", coord)
        if right:  # `(E op ...)` groups to the right, and `(... op E)` to the left.
            operands.reverse()
        result = operands[0]
        for operand in operands[1:]:
            nested = [opening, *result, closing]
            result = [*operand, operator, *nested] if right else [*nested, operator, *operand]
        return result

    def _is_type(self, item):
        """Whether `item` ends the name of a type, so that `item &&...` is a type as well."""
        if isinstance(item, Group):
            return False
        return self.packs.get(item.value, False)

    def _empty_fold(self, operator, coord):
        text = {"&&": "true", "||": "false", ",": "void()"}.get(operator.value)
        if text is None:
            raise CppDiagnostic("cpp.invalid-fold", "a fold over '" + operator.value + "' needs an element", coord)
        return [self._token(token.kind, token.value, coord) for token in self.parser._tokenize(text, "")
                if token.kind != "EOF"]


def _joined(copies):
    from pcc.frontends.cpp.parser import CppToken
    tokens = []
    for index, copy in enumerate(copies):
        tokens += ([CppToken(",", ",", copy[0].coord)] if index else []) + copy
    return tokens


def _declares(items, index):
    """Whether the parentheses at `index` initialize the object that a simple declaration names."""
    if index < 2 or index + 1 < len(items):
        return False
    name, before = items[index - 1], items[index - 2]
    if isinstance(name, Group) or name.kind != "ID":
        return False
    return (before.kind == "<" if isinstance(before, Group)
            else before.value in ("*", "&", "&&") and index > 2
            or (before.kind == "ID" or before.value.isidentifier()) and before.value not in _NO_DECLARATION)
