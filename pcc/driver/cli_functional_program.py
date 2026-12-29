"""In-process source entry for the five frontends using functional IR.

Keep imports at the selected call site so Stage1 discovers each provider
without importing every frontend on an ordinary host Python command.
"""
import os


def _program_ir(language, path, target):
    with open(path, encoding="utf-8") as stream:
        text = stream.read()
    if language == "typescript":
        from pcc.frontends.typescript.lowering import compile_source
        from pcc.frontends.typescript.modules import read_import

        return compile_source(text, path, target, read_import)
    if language == "prolog":
        from pcc.frontends.prolog.lowering import compile_source

        return compile_source(text, path, target)
    from pcc.ir.functional import compile_program

    if language == "scheme":
        from pcc.frontends.scheme.programs import elaborate

        return compile_program(elaborate(text, path), target)
    if language == "ocaml":
        from pcc.frontends.ocaml.structures import elaborate

        return compile_program(elaborate(text, path), target)
    if language == "haskell":
        from pcc.frontends.haskell.programs import elaborate

        return compile_program(elaborate(text, path), target)
    raise ValueError("unsupported source language: " + language)


def compile_functional_program(language, path, output, write_error, *, emit_ir=False, target=""):
    from pcc.frontends.python.pipeline_targets import host_target_triple

    host = host_target_triple()
    target = target or host
    try:
        if not os.path.isfile(path):
            raise ValueError("input file not found: " + path)
        from pcc.backend.self_backend_target_match import is_wasm64_triple
        wasm = is_wasm64_triple(target)
        if (not emit_ir and not wasm
                and (target != host or host not in ("arm64-apple-darwin", "x86_64-unknown-linux-gnu"))):
            raise ValueError("managed programs require a local macOS arm64 or Linux x86_64 runtime, or a wasm64 target")
        destination = output or os.path.splitext(path)[0] + (".ll" if emit_ir else ".wasm" if wasm else "")
        if os.path.realpath(destination) == os.path.realpath(path):
            raise ValueError("output would overwrite the source file: " + path)
        text = str(_program_ir(language, os.path.abspath(path), target))
        if emit_ir:
            image = text.encode("utf-8")
        else:
            from pcc.driver.cli_functional_link import link_functional_program

            image = link_functional_program(text, target)
            if wasm:
                from pcc.backend.wasm64_program import package_wasm64_program

                image = package_wasm64_program(image, destination)
        from pcc.driver.cli_shared_paths import publish_program_output
        publish_program_output(destination, image, executable=not emit_ir and not wasm)
    except (OSError, ValueError, RuntimeError) as error:
        write_error("Error: " + str(error))
        return 1
    return 0
