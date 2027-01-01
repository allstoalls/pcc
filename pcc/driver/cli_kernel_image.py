"""`pcc kernel-image FILE.py -o OUT`: a bootable AArch64 kernel from Python.

FILE.py is a freestanding module. It and the freestanding modules it imports
define ``kernel_main`` and ``kernel_trap``. pcc compiles them, generates the
entry point and exception vectors, and links a static ELF image for the chosen
load address. No assembly source, external toolchain or runtime library takes
part.
"""
from __future__ import annotations

import os
import re

from pcc.tools.work_directory import work_directory

# The triple selects the ELF container and AAPCS64; no Linux service is used.
_ABI_TRIPLE = "aarch64-unknown-linux-gnu"
# What the pcc.unsafe operations of these names call.
_MEMORY_FUNCTIONS = ("memcpy", "memmove", "memset", "strlen")
_DEFAULT_LOAD_ADDRESS = 0x40200000

_USAGE = """Usage: pcc kernel-image FILE.py -o OUT [--load-address ADDRESS] [--stack-size BYTES]

Compile a freestanding Python module, and the ones it imports, into a bootable
AArch64 EL1 kernel. The modules define kernel_main(boot_argument, image_end) and
kernel_trap(frame, vector) -> frame.

Options:
  -o PATH                   Output ELF image (required).
  --load-address ADDRESS    Physical address of the image: a multiple of 4096,
                            decimal or 0x-prefixed (default: 0x40200000).
  --stack-size BYTES        Boot stack size (default: 65536).
  -h, --help                Show this help message and exit.
"""

_SIGNATURES = (
    ("kernel_main", ("void", ("ptr", "i64")), "kernel_main(boot_argument: c_ptr, image_end: i64) -> None"),
    ("kernel_trap", ("ptr", ("ptr", "i64")), "kernel_trap(frame: c_ptr, vector: i64) -> c_ptr"),
)


class KernelImageError(ValueError):
    """The request or the kernel source is invalid."""


def _parse_number(option: str, text: str) -> int:
    try:
        return int(text, 16) if text.lower().startswith("0x") else int(text, 10)
    except ValueError:
        raise KernelImageError(option + " needs a decimal or 0x-prefixed number, not " + repr(text)) from None


def _parse_arguments(argv):
    path = ""
    output = ""
    values = {"--load-address": _DEFAULT_LOAD_ADDRESS, "--stack-size": 65536}
    index = 0
    while index < len(argv):
        argument = argv[index]
        option, separator, value = argument.partition("=")
        if option == "-o" or option in values:
            if not separator:
                index += 1
                if index >= len(argv):
                    raise KernelImageError(option + " requires a value")
                value = argv[index]
            if option == "-o":
                output = value
            else:
                values[option] = _parse_number(option, value)
        elif argument.startswith("-"):
            raise KernelImageError("unknown option: " + argument)
        elif path:
            raise KernelImageError("name only the entry module; unexpected " + argument)
        else:
            path = argument
        index += 1
    if not path:
        raise KernelImageError("missing FILE.py")
    if not output:
        raise KernelImageError("missing -o OUT")
    return path, output, values["--load-address"], values["--stack-size"]


def _check_exports(ir_text: str) -> None:
    """The generated entry code calls two functions by ABI, unchecked, and owns the rest."""
    reserved = re.search(r"^define .*@(_start|pcc_aarch64_\w+)\(", ir_text, re.MULTILINE)
    if reserved is not None:
        raise KernelImageError("kernel source redefines the generated symbol " + reserved.group(1))
    for name, expected, spelling in _SIGNATURES:
        match = re.search(r"^define (?:external )?(\S+) @" + name + r"\(([^)]*)\)", ir_text, re.MULTILINE)
        if match is None:
            raise KernelImageError('kernel source must define @c_abi_export("' + name + '") ' + spelling)
        parameters = []
        for parameter in match.group(2).split(","):
            if parameter.strip():
                parameters.append(parameter.split()[0])
        if (match.group(1), tuple(parameters)) != expected:
            raise KernelImageError(name + " must have the signature " + spelling)


def build_kernel_image(path: str, *, load_address: int = _DEFAULT_LOAD_ADDRESS,
                       stack_size: int = 65536) -> bytes:
    """Compile and link one kernel source; return the ELF image."""
    from pcc.backend.aarch64_kernel_image import link_kernel_image, symbol_references
    from pcc.backend.elf_x86_64 import parse_relocatable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.freestanding_closure import load_freestanding_closure
    from pcc.frontends.python.pipeline import _PY_RUNTIME_DIR, compile_python

    def compile_module(source: str, unit=None) -> str:
        compile_python(source, ir_path, emit_llvm_only=True, python_library=True,
                       backend="self", target_triple=_ABI_TRIPLE, freestanding_unit=unit)
        with open(ir_path, encoding="utf-8") as stream:
            return stream.read()

    with work_directory("pcc-kernel-image-") as working:
        ir_path = os.path.join(working, "kernel.ll")
        texts = [compile_module(unit.path, unit) for unit in load_freestanding_closure(path)]
        _check_exports("\n".join(texts))
        objects = [parse_relocatable(emit_owned_object(text, _ABI_TRIPLE)) for text in texts]
        undefined = symbol_references(objects)[1]
        if any(name in undefined for name in _MEMORY_FUNCTIONS):
            # The runtime's own freestanding module; it calls nothing else.
            text = compile_module(os.path.join(_PY_RUNTIME_DIR, "py", "freestanding_mem_str.py"))
            objects.append(parse_relocatable(emit_owned_object(text, _ABI_TRIPLE)))
    return bytes(link_kernel_image(objects, load_address=load_address, stack_size=stack_size))


def main(argv, write_text) -> int:
    if any(argument in ("-h", "--help") for argument in argv):
        write_text(_USAGE)
        return 0
    try:
        path, output, load_address, stack_size = _parse_arguments(argv)
    except KernelImageError as error:
        write_text("Error: " + str(error) + "\n" + _USAGE, err=True)
        return 2
    if not os.path.isfile(path):
        write_text("Error: input file not found: " + path, err=True)
        return 1
    if os.path.realpath(path) == os.path.realpath(output):
        write_text("Error: the output would replace the kernel source", err=True)
        return 1
    try:
        image = build_kernel_image(path, load_address=load_address, stack_size=stack_size)
    except Exception as error:
        # Compiler phases report source errors with unrelated exception types.
        write_text("Error: " + str(error) + "\n  note: exception_type=" + type(error).__name__, err=True)
        return 1
    temporary = output + ".pcc-link.tmp"
    try:
        with open(temporary, "wb") as stream:
            stream.write(image)
        os.replace(temporary, output)
    except OSError as error:
        write_text("Error: cannot write " + output + ": " + str(error), err=True)
        return 1
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return 0
