"""Injective ASCII spelling for compiler-owned Python identifier components.

Python-visible names remain Unicode. Explicit external ABI symbols do not
pass through this encoder. Dollar escaping keeps encoded and literal names
distinct without changing ordinary ASCII Python identifiers. ``getattr`` and
``setattr`` take any text for a name, so the other characters are escaped too.
"""

# Components may contain digits after their prefix. Escape dollar signs
# for uniqueness and punctuation outside check_simple_symbol_name's alphabet.
_PLAIN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_."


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


# The modules of the current program whose symbols another module's would hide.
_distinct_modules: dict[str, str] = {}


def set_program_modules(names) -> None:
    """Take the modules of the program that this process compiles.

    ``logging.config`` and a user's ``logging_config`` have the same symbol
    fragment. The first of them in sorted order keeps it, and each other one
    gets a ``$`` in front. A worker calls this with the names of its manifest,
    so every process of one compilation spells a module's symbols alike.
    """
    _distinct_modules.clear()
    taken = {}
    for name in sorted(names):
        suffix = _module_fragment(name)
        while suffix in taken:
            suffix = "$" + suffix
            _distinct_modules[name] = suffix
        taken[suffix] = name


def module_symbol_suffix(name: str) -> str:
    """Map a module name to the identifier fragment its symbols are built on.

    It is the namespace in ``user_<mod>_<name>``, ``.class.<mod>.<Cls>``,
    ``.classattr.<mod>.<Cls>.<attr>`` and ``_pcc_py_module_init_<mod>``.
    ``a.b``, ``a-b`` and ``a_b`` all have ``a_b``: set_program_modules keeps
    those of one program apart. A digest in every name would rename the
    symbols of most runtime archive members and compile-cache entries.
    """
    if name in _distinct_modules:
        return _distinct_modules[name]
    return _module_fragment(name)


def _module_fragment(name: str) -> str:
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
