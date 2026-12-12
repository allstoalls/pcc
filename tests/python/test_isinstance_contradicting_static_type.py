"""``isinstance(x, T)`` where the static type of ``x`` excludes ``T``.

protobuf's ``text_format.MessageToBytes`` reads::

    def MessageToBytes(message, **kwargs) -> bytes:
        text = MessageToString(message, **kwargs)   # annotated -> str
        if isinstance(text, bytes):
            return text
        return text.encode(codec)

CPython compiles the guarded branch whatever the annotations say.  pcc kept
``text`` typed ``str`` inside it and rejected the whole module with "return
type mismatch: expected 'bytes', got 'str'", so protobuf's text_format could
not be compiled.  Inside such a branch the value is whatever passed the
test, so it is dynamic there.  pcc trusts the annotation, so the branch
never runs; it only has to compile.
"""

from __future__ import annotations

import subprocess
from pathlib import Path


_SOURCE = '''
def as_text(flag) -> str:
    if flag:
        return "raw"
    return "txt"


def to_bytes(flag) -> bytes:
    text = as_text(flag)
    if isinstance(text, bytes):
        return text
    return text.encode("ascii")


def describe(flag) -> str:
    text = as_text(flag)
    if isinstance(text, bytes):
        return "bytes of length " + str(len(text))
    return "text " + text


def main() -> None:
    print(to_bytes(True), to_bytes(False))
    print(describe(True))


main()
'''


def test_isinstance_branch_the_static_type_excludes_compiles_and_runs(tmp_path: Path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "contradict.py"
    exe = tmp_path / "contradict.out"
    src.write_text(_SOURCE, encoding="utf-8")
    compile_python(str(src), str(exe), backend="self")
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=180, check=True
    )
    # CPython 3.14 prints the same.
    assert run.stdout.splitlines() == [
        "b'raw' b'txt'",
        "text raw",
    ]
