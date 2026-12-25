"""A function that waits runs when it is called, also in a module that imports
traceback and reads the handled exception in its ``except`` clauses."""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAM = '''
import threading
import traceback


class Server:
    def serve(self):
        self.stop_event = threading.Event()
        threading.Timer(0.05, self.stop_event.set).start()
        try:
            while not self.stop_event.is_set():
                self.stop_event.wait(5)
        except KeyError:
            print(traceback.format_exc())
        finally:
            print("served")
        return 5


def serve(event):
    try:
        event.wait(5)
        raise KeyError("missing")
    except KeyError:
        print(traceback.format_exc().splitlines()[-1])
    return 6


def call(function, *args):
    return function(*args)


print(Server().serve(), call(Server().serve), call(Server.serve, Server()), getattr(Server(), "serve")())
done = threading.Event()
done.set()
print(serve(done), call(serve, done), type(call(serve, done)).__name__)
'''


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "program.py", tmp_path / "program"
    source.write_text(_PROGRAM, encoding="utf-8")
    want = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert want.returncode == 0, want.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    got = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (got.returncode, got.stdout, got.stderr) == (0, want.stdout, want.stderr)
