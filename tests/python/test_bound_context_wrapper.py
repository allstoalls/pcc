"""contextlib.contextmanager and asynccontextmanager use functools.wraps.

See the contextlib decorator docs and functools.update_wrapper in Python 3.15.
"""
import os
import subprocess
import sys


def test_dynamic_method_metadata_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "decorate.py"
    source.write_text('''from contextlib import contextmanager, asynccontextmanager

events = []

class Journal:
    def entry(self, *, amount: int):
        "open"
        try:
            yield amount
        except KeyError:
            events.append("caught")
        finally:
            events.append("closed")

    async def future(self):
        yield 2

def main():
    j = Journal()
    original = j.entry
    token = object()
    Journal.entry.marker = token
    Journal.entry.__wrapped__ = 13
    first = contextmanager(original)
    Journal.entry.marker = 7
    second = contextmanager(original)
    print(first is not second, first.__wrapped__ is original, second.__wrapped__ is original)
    print(first.marker is token, second.marker, first.__dict__ is not original.__dict__)
    print(first.__name__, first.__qualname__, first.__doc__, first.__module__ == original.__module__)
    print(first.__annotate__ is original.__annotate__, first.__type_params__ == original.__type_params__)
    with first(amount=6) as value:
        print(value)
        raise KeyError(value)
    try:
        with second(amount=9) as value:
            raise ValueError(value)
    except ValueError as exc:
        print(exc.args, events)
    future = j.future
    later = asynccontextmanager(future)
    print(later.__wrapped__ is future, later.__name__)
    unbound = contextmanager(Journal.entry)
    print(unbound.__wrapped__ is Journal.entry, unbound.marker)

main()
''')
    binary = tmp_path / "decorate"
    reference = subprocess.run([sys.executable, "-I", str(source)], cwd=tmp_path,
                               capture_output=True, timeout=15, check=True)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], cwd=tmp_path, env={**os.environ, "PATH": "/nonexistent"},
                            capture_output=True, timeout=20)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, reference.stderr)
