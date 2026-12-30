"""Windows x64 target entry over the shared owned x86 selector."""

from .self_backend_x86_64_linux import _emit_x86_64_module


def emit_x86_64_windows_asm(ir_text: str) -> str:
    return _emit_x86_64_module(ir_text, windows=True)
