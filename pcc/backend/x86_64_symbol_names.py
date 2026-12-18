"""Symbol names that Intel-syntax x86-64 assembly would read as something else.

``call rax`` is an indirect call and ``eq`` is an operator, yet both are
ordinary C identifiers. The emitter writes such a name with a prefix and the
assembler removes it, so an object file always carries the source name.
"""

_PREFIX = "__pcc_sym_"

_RESERVED_NAMES = frozenset(
    {
        "al", "ah", "ax", "eax", "rax",
        "bl", "bh", "bx", "ebx", "rbx",
        "cl", "ch", "cx", "ecx", "rcx",
        "dl", "dh", "dx", "edx", "rdx",
        "sil", "si", "esi", "rsi",
        "dil", "di", "edi", "rdi",
        "bpl", "bp", "ebp", "rbp",
        "spl", "sp", "esp", "rsp",
        "fs", "gs",
        "eq", "ne", "lt", "le", "gt", "ge",
        "and", "or", "not", "mod", "shl", "shr",
    }
    | {f"r{i}" for i in range(8, 16)}
    | {f"r{i}d" for i in range(8, 16)}
    | {f"r{i}w" for i in range(8, 16)}
    | {f"r{i}b" for i in range(8, 16)}
    | {f"xmm{i}" for i in range(32)}
)


def assembly_symbol_name(name: str) -> str:
    """The spelling of ``name`` that assembly text can only read as a symbol."""
    if name.lower() in _RESERVED_NAMES or name.startswith(_PREFIX):
        return _PREFIX + name
    return name


def object_symbol_name(name: str) -> str:
    """The name an object file publishes for an assembly symbol."""
    if name.startswith(_PREFIX):
        return name[len(_PREFIX):]
    return name
