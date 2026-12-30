"""_multiprocessing's named semaphores, alone and shared with a CPython process."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.backend.linux_c_library import c_library_names
from pcc.backend.elf_x86_64 import EM_AARCH64, EM_X86_64
from pcc.frontends.python.owned_runtime_build import runtime_modules

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/runtime/py/freestanding_linux_semaphores.py"

_PROGRAM = '''
import os, sys, time
import _multiprocessing as native

name = "/pcc-test-%d" % os.getpid()
lock = native.SemLock(1, 1, 1, name, False)
print(lock.acquire(), lock.acquire(False), lock.acquire(True, 0.02), lock._is_zero())
pid = os.fork()
if pid == 0:
    time.sleep(0.1)
    native.SemLock._rebuild(lock.handle, 1, 1, name).release()
    os._exit(7)
print(lock.acquire(), os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), lock._is_zero())
lock.release()
for change in (lambda: native.SemLock(1, 0, 1, name, False), lambda: native.sem_unlink(name),
               lambda: native.sem_unlink(name), lambda: native.SemLock._rebuild(0, 1, 1, name),
               lambda: native.SemLock._rebuild(0, 1, 1, "/a/b"), lambda: native.SemLock(1, 1, 1, "/" + "n" * 300, False)):
    try:
        print(type(change()).__name__)
    except OSError as error:
        print(type(error).__name__, error.errno)
if len(sys.argv) > 1:
    shared = native.SemLock(1, 0, 5, sys.argv[1], False)
    print("ready", flush=True)
    print([shared.acquire(True, 20) for _ in range(3)], shared.acquire(False), flush=True)
    native.SemLock._rebuild(0, 1, 5, sys.argv[1] + "-back").release()
'''


@pytest.mark.parametrize("machine,target", ((EM_X86_64, "x86_64-unknown-linux-gnu"), (EM_AARCH64, "aarch64-unknown-linux-gnu")))
def test_shared_libraries_get_every_semaphore_function(machine, target):
    exported = set(re.findall(r'@c_abi_typed_export\("(sh?e?m_\w+)"', SOURCE.read_text(encoding="utf-8")))
    assert len(exported) == 12 and exported == {name for name in c_library_names(machine) if name.startswith(("sem_", "shm_"))}
    assert SOURCE.stem in runtime_modules(str(ROOT / "pcc/runtime"), target)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # _multiprocessing is a port for macOS and Linux
def test_named_semaphores_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    import _multiprocessing

    program, binary = tmp_path / "semaphores.py", tmp_path / "semaphores"
    program.write_text(_PROGRAM, encoding="utf-8")
    want = subprocess.run([sys.executable, str(program)], capture_output=True, text=True, timeout=60)
    assert want.returncode == 0, want.stderr
    expected = want.stdout
    if sys.platform == "linux":  # glibc 2.36 still calls the long name invalid, glibc 2.39 calls it too long
        expected = expected.removesuffix("OSError 22\n").removesuffix("OSError 36\n") + "OSError 36\n"
    python_program_compiler(str(program), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    done = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout, done.stderr) == (0, expected, want.stderr)

    # The program sleeps on a semaphore that this process posts, and the reverse.
    name = "/pcc-shared-%d" % os.getpid()
    back = _multiprocessing.SemLock(1, 0, 5, name + "-back", False)
    try:
        running = subprocess.Popen([str(binary), name], stdout=subprocess.PIPE, text=True)
        try:
            while running.stdout.readline() not in ("ready\n", ""):
                pass
            mine = _multiprocessing.SemLock._rebuild(0, 1, 5, name)
            for _ in range(3):
                mine.release()
            assert running.communicate(timeout=60)[0] == "[True, True, True] False\n"
            assert running.returncode == 0 and back.acquire(True, 20)
        finally:
            running.kill()
            _multiprocessing.sem_unlink(name)
    finally:
        _multiprocessing.sem_unlink(name + "-back")
