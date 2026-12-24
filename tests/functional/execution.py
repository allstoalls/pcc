"""Native execution of a program from the functional middle layer.

The observer, startup and linking are those of the Java object domain. The
observer counts every handle and object, so a program that leaks, drops twice
or uses a dropped value fails even when its output is right.
"""
import os
from pathlib import Path
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.ir.functional.primitives import LIBRARY
from tests.java.object_execution import (
    DARWIN, DARWIN_STARTUP, HOST, LINUX_STARTUP, Outcome, UNAVAILABLE, observer_object,
)


def link(module, entry="run"):
    if HOST != DARWIN and any(item.name in LIBRARY for item in module.functions if item.is_declaration):
        pytest.skip("the static test link has no mathematical library")
    program = emit_owned_object(str(module), HOST)
    if HOST == DARWIN:
        from pcc.backend import macho_exec, macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file
        sections, undefined = assemble_file(DARWIN_STARTUP.replace("ENTRY", entry))
        startup = macho_obj.emit_object(sections, undefined=undefined)
        return macho_exec.link_executable([program, observer_object(), startup])
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file
    return link_static_executable([assemble_file(LINUX_STARTUP.replace("ENTRY", entry)),
                                   parse_relocatable(observer_object()), parse_relocatable(program)], entry="_start")


def execute(module, directory, rounds=1, timeout=20, text=""):
    """Run `rounds` times in one process, in `directory`, with `text` as standard input.

    Outcome.growth is what the last round kept.
    """
    path = Path(directory) / "program"
    path.unlink(missing_ok=True)  # macOS kills a program whose signed file was rewritten in place.
    path.write_bytes(link(module))
    os.chmod(path, 0o755)
    return Outcome(subprocess.run([str(path), "0", str(rounds)], input=text.encode(), capture_output=True,
                                  timeout=timeout, cwd=directory))
