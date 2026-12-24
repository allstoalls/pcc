"""Native execution of a program from the functional middle layer.

The observer, startup and linking are those of the Java object domain. The
observer counts every object, so a program that leaks, drops twice or uses a
dropped value fails even when its output is right.
"""
import os
from pathlib import Path
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.ir.functional.primitives import LIBRARY
from tests.java.object_execution import (
    DARWIN, DARWIN_STARTUP, HOST, LINUX_STARTUP, Outcome, UNAVAILABLE, c_object, observer_object,
)


NO_LIBRARY = None if HOST == DARWIN else UNAVAILABLE or "the static test link has no C library"


def programs(directory, suffix, *calling):
    """The names of a directory's programs, as parameters of a test. Those in `calling` need the C library."""
    gate = pytest.mark.pcc_gate(unavailable=NO_LIBRARY)
    return [pytest.param(path.stem, marks=gate) if path.stem in calling else path.stem
            for path in sorted(directory.glob("*" + suffix))]


def link(module, entry="run", objects=()):
    """The program with `objects`, which C code became."""
    used = sorted(item.name for item in module.functions if item.is_declaration and item.name in LIBRARY)
    assert not (used and NO_LIBRARY), (NO_LIBRARY, used)
    program = emit_owned_object(str(module), HOST)
    if HOST == DARWIN:
        from pcc.backend import macho_exec, macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file
        sections, undefined = assemble_file(DARWIN_STARTUP.replace("ENTRY", entry))
        startup = macho_obj.emit_object(sections, undefined=undefined)
        return macho_exec.link_executable([program, observer_object(), *objects, startup])
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file
    return link_static_executable([assemble_file(LINUX_STARTUP.replace("ENTRY", entry)),
                                   *map(parse_relocatable, (observer_object(), *objects, program))], entry="_start")


def execute(module, directory, rounds=1, timeout=20, text="", objects=()):
    """Run `rounds` times in one process, in `directory`, with `text` as standard input.

    The program first runs without dead objects of its own, so the observer sees
    the end of every object. Then it may keep three of each size, and must behave
    alike. Outcome.growth is what the last round kept.
    """
    path = Path(directory) / "program"
    path.unlink(missing_ok=True)  # macOS kills a program whose signed file was rewritten in place.
    path.write_bytes(link(module, objects=objects))
    os.chmod(path, 0o755)
    alone, keeping = (Outcome(subprocess.run(
        [str(path), "0", str(rounds), kept], input=text.encode(), capture_output=True, timeout=timeout, cwd=directory))
        for kept in "03")
    for name in ("status", "output", "errors", "growth"):
        assert getattr(keeping, name) == getattr(alone, name), "kept dead objects change the " + name
    return alone
