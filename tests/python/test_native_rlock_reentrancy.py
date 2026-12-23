"""RLock recursion and context exits must leave the mutex unowned."""

import os
import subprocess

from pcc.frontends.python.pipeline import compile_python


def test_rlock_recursion_and_conditional_context_exit(tmp_path, pcc_runtime_archive):
    source = tmp_path / "rlock_scope.py"
    source.write_text('''
from threading import RLock
lock = RLock()
def release_unowned() -> str:
    try:
        lock.release()
    except RuntimeError as error:
        return str(error)
    return "still owned"
def nested():
    with lock:
        with lock:
            return 42
def branch(flag: bool):
    with lock:
        if flag:
            return 10
    return 20
def main():
    print(nested(), release_unowned())
    print(branch(False), release_unowned())
    print(branch(True), release_unowned())
main()
''', encoding="utf-8")
    binary = tmp_path / "rlock_scope"
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10,
                                env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert result.returncode == 0, f"GC{backend}: {result.stderr}"
        assert result.stdout == (
            "42 cannot release un-acquired lock\n"
            "20 cannot release un-acquired lock\n"
            "10 cannot release un-acquired lock\n"
        ), f"GC{backend}: {result.stdout}"
