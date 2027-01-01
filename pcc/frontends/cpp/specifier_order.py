"""The order of declaration specifiers, N4659 [dcl.spec]/1: `int constexpr n = 1;` is `constexpr int n = 1;`.

The specifiers of a decl-specifier-seq can come in any order. The parsers read
the storage class, `constexpr`, `inline` and the like before the type, so a
unit with such a specifier after its type gets its tokens in that order. The
other tokens keep their order, and each token keeps its coordinate.

Only a type can stand before such a specifier: an identifier, a word of the
fundamental types, a list of template arguments or `decltype(...)`. In front of
a declaration they follow the parameters of a template or, in C++20, a
constraint, which stay where they are.
"""
from pcc.frontends.cpp.declarators import separator_at

_MOVED = frozenset(("static", "extern", "thread_local", "constexpr", "constinit", "consteval", "inline", "typedef",
                    "mutable", "virtual", "friend", "explicit"))
WORDS = frozenset(("auto", "bool", "char", "char8_t", "char16_t", "char32_t", "double", "float", "int", "long", "short",
                    "signed", "unsigned", "void", "wchar_t", "__int128"))
CV = frozenset(("const", "volatile"))
_CONSTRAINT = frozenset(("requires", "&&", "||"))


def ordered(tokens, keywords):
    """The tokens of a unit, where every such specifier is before the type of its declaration."""
    def names(token):
        return token.kind == "ID" and token.value not in keywords

    result = None
    for index, token in enumerate(tokens):
        if token.value in _MOVED and index and token.kind not in ("STRING_LITERAL", "CHAR_CONST"):
            before = (tokens if result is None else result)[index - 1]
            if names(before) or before.value in WORDS or before.value in CV or before.value in (">", ">>", ")"):
                result = list(tokens) if result is None else result
                start = type_start(result, index, names)
                if start is not None:
                    result[start:index + 1] = [token, *result[start:index]]
    return tokens if result is None else result


def type_start(tokens, end, names):
    """Where the specifiers before `end` start, or None if no type is among them."""
    index, typed = end, False
    while index:
        before = tokens[index - 1]
        if before.value in _MOVED or before.value in CV or before.value in ("typename", "class", "struct", "union", "enum"):
            index -= 1
        elif before.value in WORDS or names(before):
            typed, index = True, index - 1
        elif before.value in (">", ">>"):
            opening = opening_of(tokens, index - 1)
            if opening is None or not names(tokens[opening - 1]):  # `template <...>` or a comparison.
                break
            typed, index = True, opening - 1
        elif before.value == ")":
            opening = opening_of(tokens, index - 1)
            if opening is None or tokens[opening - 1].value != "decltype":
                break
            typed, index = True, opening - 1
        elif before.value == "::" or before.value == ":" and index > 1 and separator_at(tokens, index - 2):
            index -= 1 if before.value == "::" else 2
        else:
            break
    if not typed or index and tokens[index - 1].value in _CONSTRAINT:
        return None
    return index


def opening_of(tokens, index):
    """The index of the bracket that the one at `index` closes, or None.

    Between two parentheses `<` and `>` can compare: there only a pair of them is a list."""
    closing = []
    while index > 0:
        value = tokens[index].value
        if value in (")", "]", "}", ">"):
            closing.append(value)
        elif value == ">>":
            closing += (">", ">")
        elif value == "<":
            if closing[-1] == ">":
                closing.pop()
        elif value in ("(", "[", "{"):
            while closing and closing[-1] == ">":
                closing.pop()
            if not closing:
                return None  # A comparison.
            closing.pop()
        elif value == ";":
            return None
        if not closing:
            return index
        index -= 1
    return None
