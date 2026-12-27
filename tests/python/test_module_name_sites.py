"""A read of a module's name notes where the namespace has it: what happens to the namespace later still counts."""

from __future__ import annotations

import subprocess
import sys
import textwrap

PROVIDER = "value = 1\nother = 'other'\n"
PROGRAM = """
    import provider


    def read():
        return provider.value


    def attempt():
        try:
            return read()
        except AttributeError as error:
            return str(error)


    def grow(first, last):
        for number in range(first, last):
            setattr(provider, f"name{number}", number)


    def shrink(first, last):
        for number in range(first, last):
            delattr(provider, f"name{number}")


    print(read(), read())
    provider.value = [2]
    print(read(), read())
    grow(0, 400)
    print(read(), provider.name399)
    shrink(0, 390)
    grow(1000, 1700)
    provider.value = "three"
    print(read(), read(), provider.name395, provider.other)
    del provider.value
    print(attempt())
    grow(2000, 2100)
    provider.value = 4
    print(read(), read())
    names = vars(provider)
    del names["value"]
    names["".join(["va", "lue"])] = 5
    print(read(), read())
    names["".join(["va", "lue"])] = 6
    print(read(), attempt())
    names.clear()
    provider.value = 7
    print(read(), read(), list(names))
    """


def test_the_namespace_answers_every_read(tmp_path, python_program_compiler, pcc_runtime_archive):
    (tmp_path / "provider.py").write_text(PROVIDER, encoding="utf-8")
    source, binary = tmp_path / "sites.py", tmp_path / "sites.out"
    source.write_text(textwrap.dedent(PROGRAM), encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout == expected.stdout
