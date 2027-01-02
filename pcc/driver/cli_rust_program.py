"""`pcc FILE.rs -o OUT`: one Rust crate-root file with `fn main()` to an executable.

Step 4 of "Command-line entry" in docs/multilanguage-roadmap.md. The crate is
admitted and lowered by the owned Rust frontend (no rustc check), emitted by
the self backend and linked by pcc's own linker; no rustc, C compiler or
external linker runs. The startup has no Rust semantics: it calls `main` and
exits 0. println!/eprintln! write through pcc/frontends/rust/std_output.py.

`--target` selects one of the five program targets of cli_program_link.py on any
host. cli_core imports this module on use; native pcc1 contains it.
"""
import os

from pcc.driver.cli_go_program import host_go_target
from pcc.driver.cli_program_link import link_source_program, program_target, publish_program


def host_rust_target():
    """The owned Rust program target for this host, or "" when none exists."""
    return host_go_target()


def link_rust_program(compilation, target):
    symbol = compilation.symbols.get("main")
    if symbol is None:
        raise ValueError("the crate root declares no fn main")
    main = compilation.module.globals.get(symbol)
    if main is None or main.args or str(main.function_type.return_type) != "void":
        raise ValueError("fn main must take no parameters and return (); other main signatures are not implemented")
    return link_source_program(compilation.module, compilation.emit_object(), symbol, target)


def compile_rust_program(path, output, write_error, target=""):
    """Compile PATH to OUTPUT; report through write_error; return the exit status."""
    from pcc.frontends.rust import compile_rust
    from pcc.frontends.rust.syntax import RustError
    if not os.path.isfile(path):
        write_error("Error: input file not found: " + path)
        return 1
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    try:
        target = program_target(target, host_rust_target())
        compilation = compile_rust(source, target_triple=target)
        publish_program(path, output, link_rust_program(compilation, target), target)
    except RustError as error:
        # The text of the one file has lines and columns, and no name.
        write_error("Error: " + path + (":" if str(error)[:1].isdigit() else ": ") + str(error))
        return 1
    except (OSError, RuntimeError, ValueError) as error:
        write_error("Error: " + str(error))
        return 1
    return 0
