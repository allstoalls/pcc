"""Measure operations using Python 3.15 declarations after module loading."""

lazy from declarations_support import increment


def identité[T](value: T) -> T:
    return value


type Values[T] = tuple[T, ...]
type Args[*Ts] = tuple[*Ts]
type Signature[**P] = P


def unicode_name(count: int) -> int:
    total = 0
    for 数 in range(count):
        # The decomposed spelling must address the same function as é.
        total += identité(数)
    return total


def type_parameters(count: int) -> int:
    total = 0
    for i in range(count):
        params = identité.__type_params__
        total += (params[0].__name__ == "T") + len(Args.__type_params__) + len(Signature.__type_params__)
    return total


def lazy_alias(count: int) -> int:
    total = 0
    for i in range(count):
        args = Values.__value__.__args__
        total += (args[0] is Values.__type_params__[0]) + (args[1] is Ellipsis)
    return total


def template(count: int) -> int:
    total = 0
    for i in range(count):
        result = t"v={i!r:04d}"
        part = result.interpolations[0]
        total += part.value + len(part.expression) + len(part.format_spec)
    return total


def imported(count: int) -> int:
    total = 0
    for i in range(count):
        total += increment(i)
    return total


CASES = {
    "python.lexical.unicode-identifiers": (unicode_name, 2016),
    "python.typing.annotation-scopes": (type_parameters, 192),
    "python.typing.lazy-aliases": (lazy_alias, 128),
    "python.lexical.template-strings": (template, 2272),
    "python.imports.lazy": (imported, 2080),
}
