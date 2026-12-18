"""A raw-pointer provider function is called natively however it is named.

A raw address is not an object, so a provider function whose signature
carries one (a ``c_ptr`` parameter, for example) has no Python callable form.
``from m import f`` already calls its native symbol directly. ``m.f`` and
``import m as alias; alias.f`` must do the same instead of packing the
address into the argument tuple of the live binding's object call. When the
provider parameter is an ordinary object parameter, the diagnostic names it.
"""

from __future__ import annotations

import subprocess
import textwrap
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline import compile_python


PROVIDER = '''
from pcc.extern import c_ptr
from pcc.unsafe import load_i8


def first_byte(text: c_ptr) -> int:
    return load_i8(text, 0)


def byte_at(text: c_ptr, index: int) -> int:
    return load_i8(text, index)


def plain_first_byte(text) -> int:
    return load_i8(text, 0)
'''


def _write(directory: Path, app: str) -> Path:
    (directory / "raw_provider.py").write_text(PROVIDER.lstrip(), encoding="utf-8")
    path = directory / "app.py"
    path.write_text(textwrap.dedent(app).lstrip(), encoding="utf-8")
    return path


@pytest.mark.parametrize("app", [
    """
    import raw_provider as native
    from pcc.unsafe import cstr

    print(native.first_byte(cstr("B")) + native.byte_at(index=1, text=cstr("AB")))
    """,
    """
    import raw_provider
    from pcc.unsafe import cstr

    print(raw_provider.first_byte(cstr("B")) + raw_provider.byte_at(cstr("AB"), 1))
    """,
    """
    from raw_provider import byte_at, first_byte
    from pcc.unsafe import cstr

    print(first_byte(cstr("B")) + byte_at(cstr("AB"), 1))
    """,
], ids=["module-alias", "module", "from-import"])
def test_raw_pointer_provider_is_called_natively(tmp_path: Path, app: str) -> None:
    source = _write(tmp_path, app)
    exe = tmp_path / "app"
    compile_python(str(source), str(exe), ir_scaffold_mode="on", backend="self")
    done = subprocess.run([str(exe)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout == "132\n"


@pytest.mark.parametrize("app", [
    """
    import raw_provider as native
    from pcc.unsafe import cstr

    print(native.plain_first_byte(cstr("A")))
    """,
    """
    from raw_provider import plain_first_byte
    from pcc.unsafe import cstr

    print(plain_first_byte(text=cstr("A")))
    """,
], ids=["module-alias", "from-import-keyword"])
def test_raw_pointer_for_an_object_parameter_names_it(tmp_path: Path, app: str) -> None:
    source = _write(tmp_path, app)
    with pytest.raises(Exception) as caught:
        compile_python(str(source), str(tmp_path / "app"), ir_scaffold_mode="on", backend="self")
    message = str(caught.value)
    assert "raw pointer passed to object parameter 'text' of" in message
    assert "annotate the parameter c_ptr" in message
    assert "app.py:4:" in message
