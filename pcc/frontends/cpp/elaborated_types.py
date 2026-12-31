"""Where a class-key is part of an elaborated type specifier, such as `struct S *p`.

N4659 [dcl.type.elab]. The other class-keys declare or define a class. The
token after the name tells them apart: `;`, `{`, `:` and `final {` belong to a
class, which can be a specialization of a class template.
"""

CLASS_KEYS = ("class", "struct", "union")


def final_specifier(tokens, index):
    """[class]/2: whether `final` at `index`, after the name of a class, is not the name of an object or a function."""
    from pcc.frontends.cpp.declarators import separator_at
    following = tokens[index + 1].value
    return tokens[index].value == "final" and (
        following in ("{", "final") or following == ":" and not separator_at(tokens, index + 1))


def _separator(tokens, index):
    """The number of tokens of a `::` at `index`. A single colon begins a base-clause."""
    if tokens[index].value == "::":
        return 1
    return 2 if tokens[index].value == ":" and tokens[index + 1].value == ":" else 0


def _name_end(tokens, index):
    """The token after the class name at `index`, or None, and the last identifier of the name."""
    from pcc.frontends.cpp.enclosed_callees import angles_end
    index += _separator(tokens, index)
    if tokens[index].kind != "ID":
        return None, None
    while True:
        if tokens[index].value == "template":
            index += 1
        name = tokens[index]
        index += 1
        if tokens[index].value == "<":
            index = angles_end(tokens, index, half=True)
            if index is None:
                return None, name
        separator = _separator(tokens, index)
        if not separator or tokens[index + separator].kind != "ID" and tokens[index + separator].value != "template":
            return index, name
        index += separator


def specialization_name(tokens, index):
    """The last identifier of a name with template arguments after the class-key at `index`, as in `struct C<int> x`.

    The second result is whether the name is qualified. The class-key then makes it a type, as `typename` does.
    """
    end, name = _name_end(tokens, index + 1)
    if end is None or not any([token.value == "<" for token in tokens[index + 1:end]]):
        return None
    at = next(position for position in range(index + 1, end) if tokens[position] is name)
    return name, tokens[at - 1].value in (":", "::", "template")


def names_type(tokens, index):
    """Whether the class-key at `index` names a type, and does not declare or define a class there."""
    index += 1
    if tokens[index].value == "alignas":
        return False
    end = _name_end(tokens, index)[0]
    if end is None:
        return False
    if tokens[end].value == "final":
        return not final_specifier(tokens, end)
    return tokens[end].value not in (";", "{", ":")


def class_ahead(tokens, index):
    """Whether the declaration at `index` declares or defines a class, rather than an entity of a class type."""
    return tokens[index].value in CLASS_KEYS and not names_type(tokens, index)
