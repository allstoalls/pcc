"""A native child must publish bytes before exit on both independent pipes."""
import sys
import subprocess

import pytest


SOURCE = """\
import os
from select import select
import subprocess

def main():
    args = ['/bin/sh', '-c', 'printf "$EXAMPLE"; printf err >&2; /bin/sleep 1; exit 7']
    proc = subprocess.Popen(args, env={'EXAMPLE': 'live'}, cwd='/', stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, close_fds=True)
    out, err = proc.stdout, proc.stderr
    try:
        print(select([out], [], [], 2.0)[0] == [out])
        print(os.read(out.fileno(), 32) == b'live')
        print(os.read(err.fileno(), 32) == b'err')
        print(proc.poll() is None)
        print(proc.wait() == 7 and proc.poll() == 7)
        print(os.read(out.fileno(), 32) == b'')
    finally:
        out.close()
        err.close()
    other = subprocess.Popen(['/bin/sleep', '10'], env={}, cwd='/', stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, close_fds=True)
    try:
        other.terminate()
        print(other.wait() == -15)
        other.kill()
    finally:
        other.stdout.close()
        other.stderr.close()

main()
"""


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin posix_spawn file actions")
def test_darwin_child_streams(tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler):
    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    source = tmp_path / "child_streams.py"
    source.write_text(SOURCE)
    binary = tmp_path / "child_streams"
    python_program_compiler(str(source), str(binary), backend="self",
                            ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for cmd in ([sys.executable, "-I", str(source)], [str(binary)]):
        run = subprocess.run(cmd, cwd=tmp_path, timeout=15, capture_output=True)
        assert (run.returncode, run.stdout, run.stderr) == (0, b"True\n" * 7, b"")
