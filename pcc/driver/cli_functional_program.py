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
    from pcc.driver.cli_program_link import program_path, program_target, publish_program
    from pcc.frontends.python.pipeline_targets import host_target_triple

    try:
        if not os.path.isfile(path):
            raise ValueError("input file not found: " + path)
        target = program_target(target, host_target_triple())
        destination = output or (os.path.splitext(path)[0] + ".ll" if emit_ir else program_path(path, "", target))
        if os.path.realpath(destination) == os.path.realpath(path):
            raise ValueError("output would overwrite the source file: " + path)
        text = str(_program_ir(language, os.path.abspath(path), target))
        if emit_ir:
            from pcc.driver.cli_shared_paths import publish_program_output

            publish_program_output(destination, text.encode("utf-8"), executable=False)
        else:
            from pcc.driver.cli_functional_link import link_functional_program

            publish_program(path, destination, link_functional_program(text, target), target)
    except (OSError, ValueError, RuntimeError) as error:
        write_error("Error: " + str(error))
        return 1
    return 0
