"""The GNU attributes that move to the start of a declaration: `aligned` of an object and `weak` of a function or object.

GCC manual, "Common Variable Attributes": `int __attribute__((aligned(16))) x;`
requests an alignment as `alignas(16) int x;` does, and so does the attribute at
the start of the declaration or after the declarator. A unit gets these tokens
as `alignas` at the start, with two differences that `CppToken.gnu` marks: on a
data member or a class the attribute cannot weaken the alignment, and a request
is dropped then; for another object the weaker alignment is not implemented.

The attribute without an operand asks for the greatest alignment of the target,
which is 16. In a typedef, in a parameter, on a function, on one declarator of
several and beside an attribute that is not inert it stays where it is, and the
parser diagnoses it.

`struct __attribute__((aligned(16))) S {...};` and `struct S {...} __attribute__((aligned(16)));`
are `struct alignas(16) S {...};`, and the parser reads them so.

`extern "C" void f() __attribute__((weak));` declares what the same attribute at
the start does, and so does `int x __attribute__((weak)) = 1;`. The parser reads it there.
"""
from pcc.frontends.c.codegen.c_gnu_attributes import INERT
from pcc.frontends.cpp.specifier_order import CV, WORDS, opening_of, type_start

_STARTS = frozenset((";", "{", "}"))
CLASS_KEYS = ("struct", "class", "union")


def aligned_first(tokens, keywords, make):
    """The tokens of a unit with `alignas(n)` at the start of such declarations; `make(like, kind, value)` makes a token."""
    if not any(token.value in ("aligned", "__aligned__", "weak", "__weak__") for token in tokens):
        return tokens

    def names(token):
        return token.kind == "ID" and token.value not in keywords

    result, index = list(tokens), 0
    while index < len(result):
        if result[index].value == "__attribute__":
            end = _group_end(result, index)
            operands = _operands(result[index:end])
            start = None if operands is None else _class_head(result, index)
            if operands is not None and start is None:
                start = _start(result, index, end, names)
            if start is not None:
                like = result[index]
                specifiers = []
                for operand in operands:
                    keyword = make(like, "ALIGNAS", "alignas")
                    keyword.gnu = True
                    specifiers += [keyword, *(operand or [make(like, "LPAREN", "("), make(like, "INT_CONST_DEC", "16"),
                                                          make(like, "RPAREN", ")")])]
                result[start:end] = [*specifiers, *result[start:index]]
                index += len(specifiers) - 1
            elif _only_weak(result[index:end]):
                start = _function_start(result, index, end, names)
                if start is None:
                    start = _start(result, index, end, names)
                if start is not None:
                    result[start:end] = [*result[index:end], *result[start:index]]
                    index = end - 1
        index += 1
    return result


def _class_head(tokens, index):
    """The token after the class-key if the attribute at `index` follows it or the body of its class, or None."""
    if index and tokens[index - 1].value in CLASS_KEYS:
        return index if index < 2 or tokens[index - 2].value not in ("enum", "<", ",") else None
    if not index or tokens[index - 1].value != "}":
        return None
    depth, index = 0, index - 1
    while index >= 0:
        depth += {"}": 1, "{": -1}.get(tokens[index].value, 0)
        if not depth:
            break
        index -= 1
    while index > 0 and tokens[index - 1].value not in (";", "{", "}", "(", ")", "="):
        index -= 1
        if tokens[index].value in CLASS_KEYS and tokens[index - 1].value not in ("enum", "<", ","):
            return index + 1
    return None


def _group_end(tokens, index):
    """The token after the attribute at `index`."""
    index, depth = index + 1, 0
    while index < len(tokens):
        depth += {"(": 1, ")": -1}.get(tokens[index].value, 0)
        index += 1
        if depth <= 0:
            break
    return index


def _only_weak(group):
    names = [token.value.strip("_") for token in group[3:-2] if token.value != ","]
    return "weak" in names and all([name == "weak" or name in INERT for name in names])


def _function_start(tokens, index, end, names):
    """Where `type name(...) __attribute__((weak));` or `type __attribute__((weak)) name(...)` starts, or None."""
    if not index or _begins(tokens, index):
        return None
    name = index
    if tokens[index - 1].value == ")" and tokens[end].value == ";":
        name = opening_of(tokens, index - 1)
        if name is None or name < 2 or not names(tokens[name - 1]):
            return None
        name -= 1
        while tokens[name - 1].value in ("*", "&") or tokens[name - 1].value in CV:
            name -= 1
    elif not names(tokens[end]) and tokens[end].value not in ("*", "&"):
        return None
    start = type_start(tokens, name, names)
    return start if start is not None and (not start or _begins(tokens, start)) else None


def _operands(group):
    """The tokens after each `aligned` of `__attribute__((...))`, or None if the list has another effect or no `aligned`."""
    found, position = [], 3
    if [token.value for token in group[1:3]] != ["(", "("]:
        return None
    while position < len(group) - 2:
        value = group[position].value
        position += 1
        if value == ",":
            continue
        name = value[2:-2] if value.startswith("__") and value.endswith("__") else value
        operand = []
        if group[position].value == "(":
            end = _closing(group, position)
            operand, position = group[position:end], end
        if name == "aligned":
            found.append(operand)
        elif name not in INERT:
            return None
    return found or None


def _closing(tokens, index):
    depth = 0
    while True:
        depth += {"(": 1, ")": -1}.get(tokens[index].value, 0)
        index += 1
        if not depth:
            return index


def _start(tokens, index, end, names):
    """Where the declaration of an object with the attribute at `index` starts, or None."""
    if not index or _begins(tokens, index):  # Before the declaration.
        return index if end < len(tokens) and (names(tokens[end]) or tokens[end].value in WORDS or tokens[end].value in CV
                                               or tokens[end].value in ("static", "extern", "thread_local", "inline",
                                                                        "constexpr", "mutable", "typename")) else None
    if end < len(tokens) and (names(tokens[end]) or tokens[end].value in ("*", "&", "(") or tokens[end].value in CV):
        start = type_start(tokens, index, names)
    elif end < len(tokens) and tokens[end].value in (";", "=", "{", "(") and _single(tokens, end):
        name = index  # After the declarator `*name[n]`.
        while name and tokens[name - 1].value == "]":
            name = opening_of(tokens, name - 1)
            if name is None:
                return None
        name -= 1
        if name <= 0 or not names(tokens[name]):
            return None
        while tokens[name - 1].value in ("*", "&") or tokens[name - 1].value in CV:
            name -= 1
        start = type_start(tokens, name, names)
    else:
        return None
    if start is None or start and not _begins(tokens, start) or any(token.value == "typedef" for token in tokens[start:index]):
        return None
    return start


def _begins(tokens, index):
    """Whether a declaration can start at `index`: after a statement, an access label or the head of a `for`."""
    before = tokens[index - 1]
    if before.value in _STARTS or before.kind == "STRING_LITERAL":
        return True
    if before.value == ":":
        return tokens[index - 2].value in ("public", "private", "protected")
    return before.value == "(" and index > 1 and tokens[index - 2].value == "for"


def _single(tokens, index):
    """Whether no comma follows in the declaration, so the attribute's declarator is the only one."""
    depth = 0
    for token in tokens[index:]:
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(token.value, 0)
        if not depth and token.value in (";", ","):
            return token.value == ";"
        if depth < 0:
            return False
    return False
