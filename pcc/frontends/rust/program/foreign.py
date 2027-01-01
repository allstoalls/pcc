"""C code in a package: what a build script hands to `CC` and `AR` (the `cc` crate).

The commands have the form of the usual Unix tools. C and C++ go through the frontends of pcc, and the objects and
archives are written by pcc, so no other toolchain takes part.
"""
from __future__ import annotations

import os

# Options with a value in the next argument, of which nothing here depends on.
_IGNORED_PAIRS = frozenset(("-arch", "-isysroot", "--sysroot", "-MF", "-MT", "-MQ", "--param", "-x"))
_PLACES = ("-I", "-isystem", "-iquote", "-idirafter")


class Failure(Exception):
    """A command that cannot be done. The text is for the user."""


def compiler(arguments, text, directory, triple):
    """The exit code, the output and the errors of a C compiler."""
    try:
        return 0, _compile(list(arguments), text, directory, triple), ""
    except Failure as error:
        return 1, "", "error: " + str(error) + "\n"


def _compile(arguments, text, directory, triple):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import (
        TranslationUnit, _compile_translation_unit_artifact_job, _preprocess_translation_unit_source)

    if "--version" in arguments or "-dumpversion" in arguments:
        return "pcc\n"
    mode, output, inputs, places, macros, before = None, None, [], [], [], []
    at = iter(arguments)
    for argument in at:
        if argument in ("-c", "-E", "-S"):
            mode = argument
        elif argument == "-o":
            output = next(at, None)
        elif argument.startswith(_PLACES):
            name = next(p for p in _PLACES if argument.startswith(p))
            places.append(os.path.join(directory, argument[len(name):] or next(at, "")))
        elif argument[:2] in ("-D", "-U"):
            macros.append(argument if len(argument) > 2 else argument + next(at, ""))
        elif argument == "-include":
            before.append(next(at, ""))
        elif argument in ("-target", "--target"):
            triple = _triple(next(at, triple), triple)
        elif argument.startswith("--target="):
            triple = _triple(argument[9:], triple)
        elif argument in _IGNORED_PAIRS:
            next(at, None)
        elif argument == "--":
            inputs += at
        elif argument == "-" or not argument.startswith("-"):
            inputs.append(argument)
        elif argument[:2] not in ("-O", "-g", "-f", "-W", "-w", "-m", "-s", "-p", "-M"):
            raise Failure("the C compiler does not know the option `" + argument + "`")
    if mode not in ("-c", "-E") or len(inputs) != 1:
        raise Failure("the C compiler can only preprocess or compile one file")
    path = os.path.join(directory, inputs[0])
    if inputs[0] != "-":
        with open(path, encoding="utf-8", errors="surrogateescape") as stream:
            text = stream.read()
    text = "".join(['#include "' + name + '"\n' for name in before]) + text
    here = os.path.dirname(path)
    if mode == "-E":
        found = _preprocess_translation_unit_source(
            text, here, False, include_dirs=places, cpp_args=macros, target_triple=triple)
        if output is None:
            return found
        with open(os.path.join(directory, output), "w", encoding="utf-8", errors="surrogateescape") as stream:
            stream.write(found)
        return ""
    if os.path.splitext(path)[1] not in (".c", ".cc", ".cpp", ".cxx"):
        raise Failure("`" + inputs[0] + "` is neither C nor C++")
    made = _compile_translation_unit_artifact_job(
        TranslationUnit(os.path.basename(path), path, text), here, False, places, macros, None, False,
        target_triple=triple)
    name = output or os.path.splitext(os.path.basename(path))[0] + ".o"
    with open(os.path.join(directory, name), "wb") as stream:
        stream.write(emit_owned_object(made["ir_text"], triple))
    return ""


def _triple(given, own):
    """The target in the form that pcc uses. Other names of the own target mean the same."""
    parts = given.split("-")
    if parts[0] in ("arm64", "aarch64") and "apple" in parts and own.startswith("arm64-apple"):
        return own
    return given


def archiver(arguments, text, directory, triple):
    """The exit code, the output and the errors of `ar`: it writes an archive from objects."""
    from pcc.backend import ar, ar_writer

    if "--version" in arguments:
        return 0, "pcc\n", ""
    if len(arguments) < 2:
        return 1, "", "error: `ar` needs an archive\n"
    operation, path, files = arguments[0].lstrip("-"), os.path.join(directory, arguments[1]), arguments[2:]
    if operation.strip("csqrDuv"):
        return 1, "", "error: `ar " + operation + "` is not supported\n"
    members = []
    if os.path.exists(path):
        with open(path, "rb") as stream:
            members = ar.read_members(stream.read())
    for name in files:
        with open(os.path.join(directory, name), "rb") as stream:
            members.append((os.path.basename(name), stream.read()))
    with open(path, "wb") as stream:
        stream.write(ar_writer.write_archive(members))
    return 0, "", ""
