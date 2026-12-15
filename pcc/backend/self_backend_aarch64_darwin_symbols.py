from __future__ import annotations

import re

from . import BackendUnavailable
from .self_backend_target_match import is_aarch64_linux_triple
from .self_backend_module_symbols import PreparedModuleSymbols
from .self_backend_parse import RAW_SYMBOL_PREFIX, check_simple_symbol_name


def asm_symbol(name: str, module_symbols: PreparedModuleSymbols) -> str:
    check_simple_symbol_name(name)
    return asm_symbol_prevalidated(name, module_symbols)


def asm_symbol_prevalidated(
    name: str, module_symbols: PreparedModuleSymbols
) -> str:
    """Mangle a symbol already validated at the parse boundary."""

    if name.startswith(RAW_SYMBOL_PREFIX):
        raw = name[len(RAW_SYMBOL_PREFIX):]
        if not raw or name in module_symbols.internal_symbols:
            raise BackendUnavailable("raw assembler symbol " + repr(raw) + " is only an external reference")
        return raw
    prefix = "" if is_aarch64_linux_triple(module_symbols.target_triple) else "_"
    if name in module_symbols.internal_symbols:
        return f"{prefix}{module_symbols.internal_prefix}{name}"
    return f"{prefix}{name}"


def sanitize_label(value: str) -> str:
    text = value.replace(".", "dot") if "." in value else value
    if text.isascii() and (text.isidentifier() or text.isalnum()):
        return text
    return re.sub(r"[^A-Za-z0-9_]", "_", text)


def block_label(func_name: str, block_name: str) -> str:
    return f"L_{func_name}_{sanitize_label(block_name)}"


def block_edge_label(func_name: str, source: str, target: str) -> str:
    return f"L_{func_name}_{sanitize_label(source)}_to_{sanitize_label(target)}"
