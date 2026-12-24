"""Path.read_text and Path.write_text translate newlines as CPython's do."""

import os
import subprocess
import sys

import pytest


PROGRAM = '''from pathlib import Path
import sys
read = getattr(Path, 'read_text')
write = getattr(Path, 'write_text')
def main():
    source = Path(sys.argv[1])
    output = Path(sys.argv[2])
    print(ascii(read(source, encoding='utf-8')))
    print(write(output, 'a\\nb\\n', encoding='utf-8'), output.read_bytes())
    for newline in (None, '', '\\n', '\\r', '\\r\\n'):
        print(ascii(read(source, encoding='utf-8', newline=newline)))
        print(write(output, 'a\\nb\\n', encoding='utf-8', newline=newline), output.read_bytes())
    for call in (lambda: source.read_text(newline='bad'), lambda: source.write_text('text', newline='bad')):
        try:
            call()
        except ValueError as error:
            print(error)
main()
'''


@pytest.mark.integration
def test_path_text_newlines_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / 'main.py'
    source.write_text(PROGRAM)
    data = tmp_path / 'input'
    data.write_bytes(b'a\r\nb\rc\n')
    program = tmp_path / 'program'
    python_program_compiler(str(source), str(program), backend='self', runtime_archive=str(pcc_runtime_archive))
    results = []
    for command in ([str(program)], [sys.executable, str(source)]):
        results.append(subprocess.run(command + [str(data), str(tmp_path / 'output')],
                                      capture_output=True, text=True, timeout=30,
                                      env=dict(os.environ, PCC_GC_REFCOUNT_PROVENANCE_PROBE='2')))
    actual, expected = results
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, '')
