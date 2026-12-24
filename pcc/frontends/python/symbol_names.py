"""Injective ASCII spelling for compiler-owned Python identifier components.

Python-visible names remain Unicode. Explicit external ABI symbols do not
pass through this encoder. Dollar escaping keeps encoded and literal names
distinct without changing ordinary ASCII Python identifiers. ``getattr`` and
``setattr`` take any text for a name, so the other characters are escaped too.
"""

_PLAIN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"


def identifier_symbol(name: str) -> str:
    if name.isascii() and "$" not in name and not name.strip(_PLAIN):
        return name
    parts: list[str] = []
    digits = "0123456789abcdef"
    for character in name:
        code = ord(character)
        if character == "$":
            parts.append("$$")
        elif character in _PLAIN:
            parts.append(character)
        else:
            encoded = ""
            while code:
                encoded = digits[code & 15] + encoded
                code //= 16
            parts.append("$u" + encoded + "$")
    return "".join(parts)


def module_symbol_suffix(name: str) -> str:
    """Map a module name to the identifier fragment its symbols are built on.

    Not injective, and deliberately left that way for now: ``a.b``, ``a-b``,
    ``a+b`` and ``a b`` all yield ``a_b``.  The suffix is the only namespace
    separator in ``user_<mod>_<name>``, ``.class.<mod>.<Cls>``,
    ``.classattr.<mod>.<Cls>.<attr>`` and ``_pcc_py_module_init_<mod>``,
    so two modules in one multi-file compile
    whose names differ only in punctuation emit the same class global and the
    same module-init function.  ``class_gen`` then early-returns on the
    existing ``ir.Function`` and the second module silently reuses the
    first's.

    Making it injective means appending a digest, which renames symbols for
    every module whose name carries a path separator -- that is most of them
    under a path-derived name -- and so changes runtime archive members and
    compile-cache identity.  That is a deliberate migration, not a cleanup.
    """
    name = name.replace(".", "_").replace("-", "_")
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
    if not name.strip(alphabet):
        return name
    parts = []
    for character in name:
        if ord(character) >= 128:
            parts.append(identifier_symbol(character))
        else:
            parts.append(character if character in alphabet else "_")
    return "".join(parts)
