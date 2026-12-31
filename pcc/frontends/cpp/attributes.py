"""Standard attributes that only advise the reader or the optimizer.

N4659 [dcl.attr.grammar]/7: two consecutive `[` tokens appear nowhere except in
front of an attribute list, so a list can be recognized without its context.
[dcl.attr.deprecated], [dcl.attr.fallthrough], [dcl.attr.nodiscard],
[dcl.attr.unused] and [dcl.attr.depend] recommend diagnostics or permit an
optimization. C++20's `likely` and `unlikely` advise the optimizer. None changes
the meaning of a program, so their tokens are dropped before parsing.

Every other attribute stays in the token stream for the parser, which implements
`noreturn` and rejects the rest. An attribute that could change a layout or a
symbol, such as `no_unique_address` or `gnu::packed`, is therefore never lost.
`[[gnu::name]]` is `__attribute__((name))`, so it is a hint if the C frontend can
ignore that one. `gnu::noreturn` is not: it is the standard attribute.

A GNU attribute list can stand after a class-key, after the name of a namespace, after a type
and beside a declarator. It is dropped there if the C frontend can ignore all its attributes,
such as `visibility` and `unused`. GNU's `__extension__` only silences warnings and is dropped as well.

`constexpr int x asm("y") = 1;` names the symbol of `x` for the assembler. No other unit can see an object that is
declared `constexpr` alone, in a namespace or in a block, so the name is dropped there.
"""
from pcc.frontends.c.codegen.c_gnu_attributes import INERT
from pcc.frontends.cpp.specifier_order import CV, WORDS

HINTS = frozenset((
    "carries_dependency", "deprecated", "fallthrough", "likely", "maybe_unused", "nodiscard", "unlikely",
    "clang::fallthrough", "clang::lifetimebound",
))
# What a GNU list can follow inside a declaration. The rest is before a declaration or a statement.
_BEFORE_A_LIST = frozenset(("class", "struct", "union", "enum", "*", "&", "&&", "(", ",", ">", ">>", "]")) | WORDS | CV
_ASM = frozenset(("asm", "__asm__", "__asm"))
_NESTING = {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}


def without_hints(tokens):
    """The tokens without the attributes named in HINTS."""
    result, index = [], 0
    while index < len(tokens):
        if tokens[index].value == "__extension__":
            index += 1
            continue
        if tokens[index].value in _ASM and _names_internal_object(tokens, index):
            index = _group_end(tokens, index + 1)
            continue
        if tokens[index].value == "__attribute__" and result and (
                result[-1].kind == "ID" or result[-1].value in _BEFORE_A_LIST):
            after = _inert_end(tokens, index)
            if after > index:
                index = after
                continue
        end = _list_end(tokens, index)
        if end is None:
            result.append(tokens[index])
            index += 1
            continue
        kept = _kept(tokens[index + 2:end - 2])
        if kept is not None:
            result += tokens[index:index + 2] + kept + tokens[end - 2:end]
        index = end
    return result


def _names_internal_object(tokens, index):
    """Whether the `asm("name")` at `index` belongs to an object that is declared `constexpr` without a linkage."""
    if not index or tokens[index - 1].kind != "ID" and tokens[index - 1].value != "]" or (
            [token.value for token in tokens[index + 1:index + 2]] != ["("]):
        return False
    start = index
    while start and tokens[start - 1].value not in (";", "{", "}"):
        start -= 1
        if tokens[start].value in ("static", "inline", "extern"):
            return False
    return tokens[start].value == "constexpr"


def _group_end(tokens, index):
    """The token after the group that opens at `index`."""
    depth = 0
    while index < len(tokens):
        depth += _NESTING.get(tokens[index].value, 0)
        index += 1
        if not depth:
            break
    return index


def _inert_end(tokens, index):
    """The token after the `__attribute__((...))` at `index` whose attributes are all inert, or `index`."""
    if [token.value for token in tokens[index + 1:index + 3]] != ["(", "("]:
        return index
    depth, position = 2, index + 3
    while depth and position < len(tokens):
        value = tokens[position].value
        if depth == 2 and value not in (",", "(", ")"):
            name = value[2:-2] if value.startswith("__") and value.endswith("__") else value
            if name not in INERT:
                return index
        depth += _NESTING.get(value, 0)
        position += 1
    return position


def _list_end(tokens, index):
    """The token after the `]]` of the attribute list that starts at `index`, or None."""
    if tokens[index].value != "[" or index + 1 >= len(tokens) or tokens[index + 1].value != "[":
        return None
    depth = 0
    for position in range(index, len(tokens)):
        depth += _NESTING.get(tokens[position].value, 0)
        if not depth:
            return position + 1 if tokens[position - 1].value == "]" else None
    return None


def _kept(tokens):
    """The attributes of a list that are not hints, with commas between them, or None."""
    kept, first, depth = [], 0, 0
    for index in range(len(tokens) + 1):
        if index < len(tokens):
            depth += _NESTING.get(tokens[index].value, 0)
            if depth or tokens[index].value != ",":
                continue
        attribute = tokens[first:index]
        if attribute and _name(attribute) == "gnu::noreturn":
            attribute = attribute[-1:]
        if attribute and not _is_hint(_name(attribute)):
            kept += ([tokens[first - 1]] if kept else []) + attribute
        first = index + 1
    return kept or None


def _is_hint(name):
    if not name.startswith("gnu::"):
        return name in HINTS
    name = name[5:]
    name = name[2:-2] if name.startswith("__") and name.endswith("__") else name
    return name in INERT


def _name(attribute):
    """`name` or `namespace::name`, without the arguments."""
    name = ""
    for token in attribute:
        if token.value == "(":
            break
        name += token.value
    return name
