"""`pcc FILE.rs -o OUT`: one Rust crate-root file with `fn main()` to an executable.

Step 4 of "Command-line entry" in docs/multilanguage-roadmap.md. The crate is
admitted and lowered by the owned Rust frontend (no rustc check), emitted by
the self backend and linked by pcc's own linker; no rustc, C compiler or
external linker runs. The startup has no Rust semantics: it calls `main` and
exits 0. println!/eprintln! write through pcc/frontends/rust/std_output.py.

Hosts: arm64 Darwin (Mach-O, libSystem) and x86_64 Linux (static ELF, raw
system calls). `--target wasm64-unknown-unknown` links for WebAssembly on any
host. cli_core imports this module on use; native pcc1 contains it.
"""
import os

from pcc.backend.self_backend_target_match import is_wasm64_triple
from pcc.driver.cli_go_program import DARWIN, LINUX, host_go_target, program_target, write_program


def host_rust_target():
    """The owned Rust program target for this host, or "" when none exists."""
    return host_go_target()


def _startup(target, symbol):
    if target == DARWIN:
        from pcc.backend import macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file
        sections, undefined = assemble_file(
            ".section __TEXT,__text,regular,pure_instructions\n.globl _main\n.p2align 2\n_main:\n"
            "  stp x29, x30, [sp, #-16]!\n  mov x29, sp\n  bl _" + symbol + "\n"
            "  mov w0, #0\n  ldp x29, x30, [sp], #16\n  ret\n")
        return macho_obj.emit_object(sections, undefined=undefined)
    from pcc.backend.x86_64_asm_driver import assemble_file
    # _start has no return address: rsp is 16-aligned, so keep it aligned.
    return assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n  sub rsp, 16\n"
                         "  call " + symbol + "\n  mov rax, 60\n  mov rdi, 0\n  syscall\n")


def link_rust_program(compilation, target):
    symbol = compilation.symbols.get("main")
    if symbol is None:
        raise ValueError("the crate root declares no fn main")
    main = compilation.module.globals.get(symbol)
    if main is None or main.args or str(main.function_type.return_type) != "void":
        raise ValueError("fn main must take no parameters and return (); other main signatures are not implemented")
    obj = compilation.emit_object()
    if target == DARWIN:
        from pcc.backend import macho_exec
        return macho_exec.link_executable([obj, _startup(target, symbol)])
    if is_wasm64_triple(target):
        from pcc.backend.wasm64_program import link_wasm64_entry
        return link_wasm64_entry(obj, symbol)
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    return link_static_executable([_startup(target, symbol), parse_relocatable(obj)], entry="_start")


def compile_rust_program(path, output, write_error, target=""):
    """Compile PATH to OUTPUT; report through write_error; return the exit status."""
    from pcc.frontends.rust import compile_rust
    from pcc.frontends.rust.syntax import RustError
    target = program_target(target)
    if not target:
        write_error("Error: Rust programs need an arm64 Darwin or x86_64 Linux host for owned linking")
        return 1
    if not os.path.isfile(path):
        write_error("Error: input file not found: " + path)
        return 1
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    try:
        compilation = compile_rust(source, target_triple=target)
        image = link_rust_program(compilation, target)
    except (RustError, ValueError) as error:
        write_error("Error: " + str(error))
        return 1
    write_program(path, output, image, target)
    return 0
