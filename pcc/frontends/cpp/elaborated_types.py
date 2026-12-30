"""Where a class-key is part of an elaborated type specifier, such as `struct S *p`.

N4659 [dcl.type.elab]. The other class-keys declare or define a class. The
token after the name tells them apart: `;`, `{`, `:` and `final` belong to a
class, and `<` to a specialization of a class template.
"""

CLASS_KEYS = ("class", "struct", "union")


def names_type(tokens, index):
    """Whether the class-key at `index` names a type, and does not declare or define a class there."""
    index += 1
    if tokens[index].value == "alignas":
        return False

    def scope_separator(at):
        if tokens[at].value == "::":
            return 1
        # A single colon begins a base-clause.
        return 2 if tokens[at].value == ":" and tokens[at + 1].value == ":" else 0

    index += scope_separator(index)
    if tokens[index].kind != "ID":
        return False
    index += 1
    while scope_separator(index) and tokens[index + scope_separator(index)].kind == "ID":
        index += scope_separator(index) + 1
    if tokens[index].value == "final":
        # `struct S final {`, unless it is an object of that name.
        return tokens[index + 1].value not in ("{", ":", ";", "final")
    return tokens[index].value not in (";", "{", "<", ":")


def class_ahead(tokens, index):
    """Whether the declaration at `index` declares or defines a class, rather than an entity of a class type."""
    return tokens[index].value in CLASS_KEYS and not names_type(tokens, index)
