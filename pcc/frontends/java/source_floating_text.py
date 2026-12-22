"""String conversion of constant primitive operands (JLS 5.1.11, 15.29)."""


def constant_text(node):
    """UTF-16 units of a typed constant primitive expression."""
    value, dtype = node.constant, node.dtype
    if dtype == "boolean":
        return tuple(b"true" if value else b"false")
    if dtype == "char":
        return (int(value),)
    if dtype in ("float", "double"):
        node.token.error("String conversion of float and double requires owned decimal conversion",
                         code="java.unsupported.string-literals")
    return tuple(ord(character) for character in str(int(value)))
