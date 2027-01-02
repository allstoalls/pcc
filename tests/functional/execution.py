"""Native execution of a program from the functional middle layer.

The observer, startup and linking are those of the Java object domain. The
observer counts every object, so a program that leaks, drops twice or uses a
dropped value fails even when its output is right.

With PCC_RUNTIME_ARCHIVE a program also runs on the runtime of pcc, whose
collector must neither end an object in use nor leave a cycle behind.
"""
import functools
import os
from pathlib import Path
import re
import subprocess
import tempfile

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.ir.functional.primitives import LIBRARY
from tests.java.object_execution import (
    DARWIN, DARWIN_STARTUP, HOST, LINUX_STARTUP, PROGRAM, WASM64, Outcome, UNAVAILABLE, c_object, command,
    link_wasm64_observed, observer_object, provider_objects,
)


RUNTIME_OBSERVER = Path(__file__).with_name("RuntimeObserve.c")
RUNTIME_FUNCTIONS = ("pcc_debug_fatal_py", "pcc_rt_object_alloc", "pcc_rt_object_free", "pcc_rt_object_pool")
NO_LIBRARY = None if HOST in (DARWIN, WASM64) else UNAVAILABLE or "the static test link has no C library"


def programs(directory, suffix, *calling):
    """The names of a directory's programs, as parameters of a test. Those in `calling` need the C library."""
    gate = pytest.mark.pcc_gate(unavailable=NO_LIBRARY)
    return [pytest.param(path.stem, marks=gate) if path.stem in calling else path.stem
            for path in sorted(directory.glob("*" + suffix))]


def math_imports(module):
    """The functions of the C library that a program calls: those for numbers, and on macOS all others too."""
    from pcc.backend.darwin_c_library import DARWIN_C_LIBRARY
    return tuple(sorted(
        item.name for item in module.functions if item.is_declaration and (
            item.name in LIBRARY or HOST == DARWIN and "_" + item.name in DARWIN_C_LIBRARY)
    ))


def link(module, entry="run", objects=()):
    """The program with `objects`, which C code became."""
    used = math_imports(module)
    assert not (used and NO_LIBRARY), (NO_LIBRARY, used)
    program = emit_owned_object(str(module), HOST)
    if HOST == WASM64:
        return link_wasm64_observed(entry, [*objects, program])
    objects = (*objects, *provider_objects(module))
    if HOST == DARWIN:
        from pcc.backend import macho_exec, macho_obj
        from pcc.backend.arm64_asm_driver import assemble_file
        sections, undefined = assemble_file(DARWIN_STARTUP.replace("ENTRY", entry))
        startup = macho_obj.emit_object(sections, undefined=undefined)
        inputs = [program, observer_object(), *objects, startup]
        if used:
            # The standalone observer has its own allocator and no PCC runtime.
            # Keep its reference math provider out of the runtime link below.
            from tests.darwin_system_library import lend_system_library

            with pytest.MonkeyPatch.context() as patch:
                lend_system_library(patch)
                return macho_exec.link_executable(inputs)
        return macho_exec.link_executable(inputs)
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
    path = Path(directory) / PROGRAM
    path.unlink(missing_ok=True)  # macOS kills a program whose signed file was rewritten in place.
    path.write_bytes(link(module, objects=objects))
    os.chmod(path, 0o755)
    alone, keeping = (Outcome(subprocess.run(
        [*command(path), "0", str(rounds), kept], input=text.encode(), capture_output=True, timeout=timeout, cwd=directory))
        for kept in "03")
    for name in ("status", "output", "errors", "growth"):
        assert getattr(keeping, name) == getattr(alone, name), "kept dead objects change the " + name
    if HOST == DARWIN and runtime_archive() is not None:
        same_on_the_runtime(alone, module, directory, rounds, timeout, text, objects)
    return alone


def runtime_archive():
    """The runtime that the environment names, unless it is older than these objects."""
    path = os.environ.get("PCC_RUNTIME_ARCHIVE")
    return path if path and supplies_objects(path) else None


@functools.lru_cache(maxsize=None)
def supplies_objects(path):
    return b"pcc_rt_object_alloc" in Path(path).read_bytes()


@functools.lru_cache(maxsize=None)
def runtime_host(archive, library=()):
    """A macOS program of the runtime that loads others, linked once per test process.

    A program may print its own name, so this file has the name that `execute` gives.
    """
    from pcc.backend import macho_exec
    directory = tempfile.TemporaryDirectory(prefix="pcc_test_runtime_")
    path = Path(directory.name) / "program"
    observer = c_object(RUNTIME_OBSERVER.name, RUNTIME_OBSERVER, RUNTIME_OBSERVER.read_text(encoding="utf-8"))
    path.write_bytes(macho_exec.link_executable([observer], archives=[Path(archive).read_bytes()],
                                                export_symbols=tuple("_" + name for name in RUNTIME_FUNCTIONS + library)))
    path.chmod(0o755)
    return path, directory


def link_with_runtime(module, directory, archive, objects=()):
    """The command that runs `run` of the module on the runtime, without its last two arguments."""
    program = emit_owned_object(str(module), HOST)
    if HOST == DARWIN:
        from pcc.backend.macho_shared import link_shared_library
        # The program and the runtime host must agree on the math functions
        # supplied by the archive. LibSystem does not own this part of the ABI.
        from pcc.ir.stdlib_bindings import PROVIDERS
        library_names = tuple(sorted(set(math_imports(module)) | {
            f.name for f in module.functions if f.is_declaration and f.name in PROVIDERS
        }))
        library = Path(directory) / "program.dylib"
        library.unlink(missing_ok=True)
        library.write_bytes(link_shared_library(
            [program, *objects], target=HOST, identity="program", export_symbols=("_run",),
            host_import_symbols=tuple("_" + name for name in RUNTIME_FUNCTIONS + library_names)))
        return [str(runtime_host(archive, library_names)[0]), str(library)]
    from pcc.backend.owned_elf_link import link_inputs
    observer = c_object(RUNTIME_OBSERVER.name, RUNTIME_OBSERVER, RUNTIME_OBSERVER.read_text(encoding="utf-8"),
                        cpp_args=["-DLINKED"])
    paths = [Path(directory) / ("part" + str(index) + ".o") for index in range(len(objects) + 2)]
    for path, data in zip(paths, (observer, program, *objects)):
        path.write_bytes(data)
    executable = Path(directory) / "on_runtime" / "program"
    executable.parent.mkdir(exist_ok=True)
    link_inputs(target=HOST, output=str(executable), objects=[str(path) for path in paths], archives=[archive])
    executable.chmod(0o755)
    return [str(executable), ""]


class RuntimeOutcome:
    """What a program did on the runtime. `growth` is what its last run kept: objects and bytes."""

    def __init__(self, process):
        self.status, self.output = process.returncode, process.stdout.decode("utf-8")
        self.errors, self.growth, self.collections, self.cyclic = process.stderr.decode("utf-8"), None, None, None
        counts = re.search(r"runtime collections (\d+) cyclic (\d+) growth (-?\d+) (-?\d+)\n\Z", self.errors)
        if counts:
            self.errors, (self.collections, self.cyclic, *growth) = (
                self.errors[:counts.start()], map(int, counts.groups()))
            self.growth = tuple(growth)


def run_on_runtime(command, threshold, directory, rounds=1, timeout=20, text=""):
    return RuntimeOutcome(subprocess.run([*command, str(rounds), str(threshold)], input=text.encode(),
                                         capture_output=True, timeout=timeout, cwd=directory))


def same_on_the_runtime(expected, module, directory, rounds, timeout, text, objects):
    """Collect often and as usual. A dropped cycle is no growth here, unlike for the observer."""
    command = link_with_runtime(module, directory, runtime_archive(), objects)
    for threshold in (50, 2000):
        outcome = run_on_runtime(command, threshold, directory, rounds, 5 * timeout, text)
        for name in ("status", "output", "errors"):
            assert getattr(outcome, name) == getattr(expected, name), "the runtime changes the " + name
        if expected.growth is not None:
            assert outcome.growth[0] == 0, "the runtime keeps objects"
