"""Pack expansions of a template, written out for a known number of elements.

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

The definition of a class, alias or variable template is written out in the same way
for each number of arguments (variadic_templates.py). A member template in a class body
can have a pack of its own. Its expansions stay, because only a call gives their number.
If one of them names the pack of the class as well, that name becomes one that tells
the number of elements, and the expansion is written out with the member template.
"""
import re

from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic

_OPENING = {"(": ")", "[": "]", "{": "}"}
_CASTS = frozenset(("static_cast", "const_cast", "reinterpret_cast", "dynamic_cast", "template"))
_FOLDS = frozenset("+ - * / % ^ & | = < > << >> += -= *= /= %= ^= &= |= <<= >>= == != <= >= && || , .* ->*".split())
_ATTRIBUTES = frozenset(("alignas", "decltype", "__attribute__"))
_NO_DECLARATION = frozenset(("return", "throw", "new", "else", "do", "case", "goto", "delete", "co_return", "co_yield"))


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.variadic-templates", message, coord)


def element_name(pack, index):
    return "__pcc_pack_" + pack + "_" + str(index)


_OUTER = re.compile("__pcc_outer_([0-9]+)_([tv])_(.*)")


def outer_name(pack, types, size):
    """The name of a class's pack in an expansion that a member template writes out."""
    return "__pcc_outer_" + str(size) + ("_t_" if types else "_v_") + pack


class Group:
    """The items between two brackets. `<` and `>` are brackets of a template-id only."""

    def __init__(self, opening, items, closing, alias=False):
        self.opening, self.items, self.closing = opening, items, closing
        self.alias = alias  # Whether these are the arguments of an alias template.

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
        from pcc.frontends.cpp.template_defaults import named_symbol
        start = self.index
        nested, end = self.read(">")
        if end is not None:
            symbol = named_symbol(self.parser, start - 2) if self.tokens[start - 2].kind == "ID" else None
            return Group(token, nested, end, symbol is not None and symbol.kind == "alias-template")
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


def ellipsis(items):
    return [index for index, item in enumerate(items)
            if _value(item) == "..." and (not index or _value(items[index - 1]) != "sizeof")]


class Expansion:
    """Writes the items of one template. `counts` has the number of elements of each pack that its header declares.

    With `encoding`, for the symbol name: the one element stands for the expansion.
    """

    def __init__(self, parser, counts, encoding=False):
        self.parser, self.counts, self.encoding = parser, counts, encoding
        # The template parameter packs and the function parameter packs, each with whether it names types,
        # and their numbers of elements.
        self.packs, self.sizes = {}, {}
        self.kept = set()  # The packs of member templates.
        self.expanding = frozenset()  # The elements that are expansions themselves, of a pack of unknown length.
        self.elements = []  # The positions of the packs' elements in the template parameters.
        self.declared = []  # The packs of the header, each with the number of parameters and packs before it.
        self.others = 0  # The number of function parameters that are no pack.
        self.position, self.length = None, 0  # Those of the function parameter pack.
        self.parameters = None  # The group of the function's parameters.
        self.placeholder = False  # Whether the one template parameter stands for an empty list.

    def write(self, header, parameters, rest):
        """The tokens of the declaration, with every expansion written out."""
        self.parameters = parameters
        tokens = self._header(header) + self._list(rest, "{", False)
        self.require_expanded(tokens)
        return tokens

    def write_partial(self, keyword, header, name, rest):
        """A class partial specialization."""
        tokens = [keyword, *self._header(header, True), *self._list(name, "", True), *self.class_definition(rest)]
        self.require_expanded(tokens, self.packs)
        return tokens

    def require_expanded(self, tokens, packs=None):
        for name, token in self._names(tokens, packs):
            outer = self._outer(name)
            name = name if outer is None else outer[3]
            raise CppDiagnostic("cpp.invalid-pack", "the parameter pack '" + name + "' is not expanded here", token.coord)

    def _header(self, group, partial=False):
        """The template parameters: `class... A` declares the pack."""
        written = []
        for index, (clause, _) in enumerate(clauses(group.items)):
            at = ellipsis(clause)
            if at and at[0] + 2 >= len(clause):
                name = clause[at[0] + 1].value if len(clause) == at[0] + 2 else ""
                count = self.counts[len(self.declared)]
                kind = [_value(item) for item in clause[:at[0]]]
                self._add(name, kind in (["class"], ["typename"]), count)
                self.declared.append(index)
                self.elements += range(len(written), len(written) + count)
                written += [self._declared(clause[:at[0]], name, element) for element in range(count)]
            else:
                written.append(self._list(clause, "<", True))
        if not written and not partial:
            # `template<>` would start an explicit specialization.
            self.placeholder = True
            written = [[self._token(token.kind, token.value, group.opening.coord)
                        for token in self.parser._tokenize("class = void", "") if token.kind != "EOF"]]
        return [group.opening, *_joined(written), group.closing]

    def _add(self, name, types, size):
        self.packs[name], self.sizes[name] = types, size

    def _outer(self, name):
        """The match of a name that outer_name gave, for a pack that this template does not declare."""
        return None if name in self.packs else _OUTER.fullmatch(name)

    def _token(self, kind, value, coord):
        from pcc.frontends.cpp.parser import CppToken
        return CppToken(kind, value, coord)

    def _declared(self, pattern, name, index):
        tokens = self._renamed(self._list(pattern, "<", True), index)
        return [*tokens, self._token("ID", element_name(name, index), pattern[-1].coord)]

    def _names(self, tokens, packs=None):
        """The packs that these tokens name, and where."""
        for index, token in enumerate(tokens):
            if token.kind != "ID" or token.value not in (self.packs if packs is None else packs) and (
                    packs is not None or self._outer(token.value) is None):
                continue
            before = tokens[index - 1].value if index else ""
            if before in (".", "->", "::") or before == ":" and index > 1 and tokens[index - 2].value == ":":
                continue
            yield token.value, token

    def _length(self, pattern, coord):
        """[temp.variadic]/5: the number of elements of the packs in a pattern, or None if it names none."""
        names = {name for name, _ in self._names(pattern)}
        if not names:
            return None
        if self.encoding and names & self.packs.keys():
            return 1
        sizes = {self.sizes[name] if name in self.packs else int(self._outer(name)[1]) for name in names}
        if len(sizes) > 1:
            raise CppDiagnostic("cpp.invalid-pack", "the packs of this expansion have different lengths", coord)
        return sizes.pop()

    def _require_length(self, coord):
        if self.expanding:
            unsupported(coord, "the length of a pack that is another expansion is not implemented")

    def _renamed(self, tokens, index):
        named = {id(token): self._element(name, index, tokens) for name, token in self._names(tokens)}
        return [self._token(token.kind, named[id(token)], token.coord) if id(token) in named
                else token for token in tokens]

    def _element(self, name, index, tokens):
        outer = self._outer(name)
        if outer is None:
            return element_name(name, index)
        if index < int(outer[1]):
            return element_name(outer[3], index)
        # The signature with one element of a member's pack, in a class whose own pack is empty.
        types = outer[2] == "t"
        return next((element_name(own, index) for own, _ in self._names(tokens) if self.packs.get(own) is types), "0")

    def _mixed(self, tokens):
        """The tokens of an expansion that a member template writes out, or None if the class's pack is not in it."""
        if not any(self._names(tokens, self.kept)) or not any(self._names(tokens, self.packs)):
            return None
        named = {id(token): name for name, token in self._names(tokens, self.packs)}
        return [self._token(token.kind, outer_name(token.value, self.packs[token.value], self.sizes[token.value]),
                            token.coord) if id(token) in named else token for token in tokens]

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
                        [_value(item.items[at - 1]) in ("*", "&", "&&") for at in ellipsis(item.items) if at]):
                    unsupported(item.opening.coord, "this declarator of a function parameter pack is not implemented")
        elif self.position is not None:
            unsupported(next(tokens_of(clause)).coord,
                        "two function parameter packs of one function are not implemented")
        else:
            self.position, self.length = self.others, len(copies)

    def _clause(self, clause, kind, typed):
        """The copies of a clause that expands a pack, or None for any other one."""
        at = ellipsis(clause)
        if not at or at[0] == 0:
            return None  # `...` alone is a parameter list or a handler that takes anything.
        pattern, after, coord = self._list(clause[:at[0]], "", typed), clause[at[0] + 1:], clause[at[0]].coord
        mixed = self._mixed(pattern)
        if mixed is not None:
            self.kept.update([item.value for item in after if getattr(item, "kind", None) == "ID"])
            return [[*mixed, clause[at[0]], *tokens_of(after)]]
        count = self._length(pattern, coord)
        if count is None:
            if len(after) == 1 and getattr(after[0], "kind", None) == "ID" and any(self._names(pattern, self.kept)):
                self.kept.add(after[0].value)
            return None
        if len(at) > 1 or len(after) > 1 or after and getattr(after[0], "kind", None) != "ID":
            unsupported(coord, "this pack expansion is not implemented")
        copies = [self._renamed(pattern, index) for index in range(count)]
        if after:  # The names of function parameters.
            self._add(after[0].value, False, count)
            return [[*copy, self._token("ID", element_name(after[0].value, index), coord)]
                    for index, copy in enumerate(copies)]
        for index, copy in enumerate(copies):
            if self.encoding and kind != "parameters" or index in self.expanding:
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
                        written.append(self._size(self.sizes[name], item.coord))
                    index += 3
                    continue
            if isinstance(item, Group) and item.kind == "{" and _class_head(items[:index]):
                written += self._class_body(item)
            elif _value(item) is None and _introduces(items, index):
                closure = self._closure(items, index)
                written += closure[0]
                index = closure[1]
                continue
            elif isinstance(item, Group):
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

    def _closure(self, items, index):
        """A lambda-expression from its introducer to its body, and the index after it.

        The names of its captures and parameters that are packs end with it.
        """
        end = index + 1
        while end < len(items) and not (isinstance(items[end], Group) and items[end].kind == "{"):
            end += 1
        packs, sizes, kept = dict(self.packs), dict(self.sizes), set(self.kept)
        written = []
        for item in items[index:end + 1]:
            written += [item.opening, *self._list(item.items, item.kind, item.kind == "<"), item.closing] if isinstance(
                item, Group) else [item]
        self.packs, self.sizes, self.kept = packs, sizes, kept
        return written, end + 1

    def _size(self, count, coord):
        """`sizeof...(A)`, a constant of type std::size_t."""
        self._require_length(coord)
        suffix = {"unsigned long": "UL", "unsigned long long": "ULL", "unsigned": "U", "unsigned int": "U"}[
            c_size_type_name(self.parser.types.target_triple)]
        token, *_ = self.parser._tokenize(str(count) + suffix, "")
        return self._token(token.kind, token.value, coord)

    def _class_body(self, group):
        """The members between the braces of a class. The name of a pack ends with its member."""
        written, member = [], []
        for index, item in enumerate(group.items):
            member.append(item)
            following = group.items[index + 1] if index + 1 < len(group.items) else None
            if _value(item) == ";" or following is None or _ends_function(member, following):
                packs, sizes, kept = dict(self.packs), dict(self.sizes), set(self.kept)
                self._keep_header(member)
                # [namespace.udecl]/1: `using` is not a part of the declarators that an expansion repeats.
                using = _value(member[0]) == "using"
                declared = self._list(member[using:], "members", False)
                if not using or _value(declared[0]) != ";":
                    written += [*member[:using], *declared]
                self.packs, self.sizes, self.kept, member = packs, sizes, kept, []
        return [group.opening, *written, group.closing]

    def _keep_header(self, member):
        """Record the packs that a member template declares."""
        for keyword, header in zip(member, member[1:]):
            if _value(keyword) == "template" and isinstance(header, Group):
                for clause, _ in clauses(header.items):
                    at = ellipsis(clause)
                    if at and len(clause) == at[0] + 2:
                        self.kept.add(clause[-1].value)

    def class_definition(self, items):
        """The base clause and the body of a class."""
        body = next(index for index, item in enumerate(items) if isinstance(item, Group) and item.kind == "{")
        bases = self._list(items[1:body], "bases", True)
        return ([items[0], *bases] if bases else []) + self._class_body(items[body]) + list(tokens_of(items[body + 1:]))

    def _fold(self, items, typed):
        """[expr.prim.fold]: the parenthesized expression without its parentheses, or None."""
        at = ellipsis(items)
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
        mixed = self._mixed(first + last)
        if mixed is not None:
            return [*mixed[:len(first)], *before[-1:], items[at], *after[:1], *mixed[len(first):]]
        right = any(self._names(first))
        pattern, start = (first, last) if right else (last, first)
        count = self._length(pattern, coord)
        if count is None:
            return None
        self._require_length(coord)
        operands = [self._renamed(pattern, index) for index in range(count)]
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
        outer = self._outer(item.value)
        return outer[2] == "t" if outer is not None else self.packs.get(item.value, False)

    def _empty_fold(self, operator, coord):
        text = {"&&": "true", "||": "false", ",": "void()"}.get(operator.value)
        if text is None:
            raise CppDiagnostic("cpp.invalid-fold", "a fold over '" + operator.value + "' needs an element", coord)
        return [self._token(token.kind, token.value, coord) for token in self.parser._tokenize(text, "")
                if token.kind != "EOF"]


def _introduces(items, index):
    """Whether the brackets at `index` introduce a lambda-expression, and are no subscript, bound or attribute."""
    group, before = items[index], items[index - 1] if index else None
    if group.kind != "[" or index + 1 == len(items) or group.items and _value(group.items[0]) is None and (
            group.items[0].kind == "["):
        return False
    if isinstance(before, Group):
        return False
    if before is not None and (before.value in ("this", "delete", "operator", "auto") or before.kind != "ID"
                               and before.value[0].isalnum() or before.kind == "ID" and before.value != "return"):
        return False
    return isinstance(items[index + 1], Group) and items[index + 1].kind in ("(", "{", "<")


def _class_head(items):
    """Whether the braces after these items hold the members of a class."""
    for index in range(len(items) - 1, -1, -1):
        item, before = items[index], _value(items[index - 1]) if index else None
        if isinstance(item, Group):
            if item.kind == "{" or item.kind == "(" and before not in _ATTRIBUTES:
                return False
        elif item.value in ("class", "struct", "union"):
            return before != "enum"
        elif item.value in (";", "=", "enum"):
            return False
    return False


def _ends_function(member, following):
    """Whether the last item of `member` is a function body. `following` is the item after it."""
    return (isinstance(member[-1], Group) and member[-1].kind == "{" and _value(following) not in (",", ";")
            and not (isinstance(following, Group) and following.kind == "{") and not _class_head(member[:-1])
            and any([isinstance(item, Group) and item.kind == "(" for item in member]))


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


def written(parser, tokens, packs, form, expanding=frozenset()):
    """`tokens` with their expansions written out. `packs` maps each name to (whether it names types, its length)."""
    expansion = Expansion(parser, None)
    expansion.expanding = expanding
    for name, (types, size) in packs.items():
        expansion._add(name, types, size)
    items = read(parser, tokens)
    if form == "class":
        result = expansion.class_definition(items)
    else:
        result = expansion._list(items, "<" if form == "type" else "", form == "type")
    expansion.require_expanded(result, expansion.packs)
    return result
