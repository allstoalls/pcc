"""``locale`` is CPython's own; ``_locale`` below it is pcc's.

macOS reads the installed locale files directly. Linux programs provide
the C locale and its UTF-8 form.
"""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_STDLIB = _ROOT / "pcc" / "stdlib"
_PROGRAM = _ROOT / "tests" / "fixtures" / "native" / "locale_program.py"


# The program names locales that only macOS always has.
@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",))
def test_program_matches_cpython(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    expected = subprocess.run([sys.executable, str(_PROGRAM)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    executable = tmp_path / "locale_program"
    compile_python(str(_PROGRAM), str(executable), backend="self", runtime_archive=str(threaded_pcc_runtime_archive))
    ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=120)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")
    from tests.test_macho_extension_symbols import _imports
    imports = _imports(executable.read_bytes())
    assert {"_setlocale", "_localeconv", "_nl_langinfo", "_mbstowcs",
            "_wcscoll", "_wcsxfrm", "_mbrlen", "_mbrtowc", "_strcoll"}.isdisjoint(imports)


def _darwin_provider():
    spec = importlib.util.spec_from_file_location("_darwin_under_test", _STDLIB / "_locale_darwin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_darwin_categories_commit_together(monkeypatch):
    # https://pubs.opengroup.org/onlinepubs/9799919799/functions/setlocale.html
    module = _darwin_provider()
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.setenv("LANG", "POSIX")
    monkeypatch.setenv("LC_CTYPE", "C.UTF-8")
    mixed = "POSIX/C.UTF-8/POSIX/POSIX/POSIX/POSIX"
    assert module._set(0, b"") == mixed
    assert module._language_info(module.CODESET) == "UTF-8"
    assert module._set(0, b"C/C/C/C/C/..") is None
    assert module._set(0, None) == mixed
    assert module._set(0, b"C") == "C"
    assert module._set(0, b"C/POSIX") == "C/POSIX/POSIX/POSIX/POSIX/POSIX"
    assert module._set(0, mixed.encode()) == mixed
    assert module._set(-1, b"C") is None
    with pytest.raises(ValueError, match="unsupported langinfo constant"):
        module._language_info(54)
    with pytest.raises(ValueError, match="LC_COLLATE"):
        module._collation(b"DARWIN 1.0")


@pytest.mark.pcc_gate(platforms=("darwin",))
def test_darwin_installed_tables_match_cpython():
    # https://docs.python.org/3/library/locale.html
    import _locale as oracle
    module = _darwin_provider()
    old = oracle.setlocale(oracle.LC_ALL)
    samples = ("", "a", "A", "a中", "ab", "a\u0308", "ä", "ß", "eá", "éa", "ぁゝ", "中", "𝄞")
    try:
        for name in ("C", "POSIX", "C.UTF-8", "en_US.UTF-8", "fr_CA.UTF-8",
                     "de_DE.UTF-8", "ja_JP.UTF-8", "zh_CN.UTF-8", "ja_JP.SJIS",
                     "zh_CN.GB18030", "ru_RU.KOI8-R"):
            assert module._set(0, name.encode()) == oracle.setlocale(0, name)
            assert list(module._conventions().items()) == list(oracle.localeconv().items())
            for key in (*range(54), 56):
                assert module._language_info(key) == oracle.nl_langinfo(key), (name, key)
            for left in samples:
                assert module._transform(left) == oracle.strxfrm(left), (name, left)
                for right in samples:
                    assert module._compare(left, right) == oracle.strcoll(left, right), (name, left, right)
    finally:
        oracle.setlocale(oracle.LC_ALL, old)


@pytest.fixture
def linux_locale(monkeypatch):
    spec = importlib.util.spec_from_file_location("_locale_linux_under_test", _STDLIB / "_locale_linux.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ("LC_ALL", "LC_CTYPE", "LC_NUMERIC", "LANG"):
        monkeypatch.delenv(name, raising=False)
    return module


def test_linux_names_mixed_locales_like_the_c_library(linux_locale):
    module = linux_locale
    assert module._set(module.LC_ALL, None) == "C"
    assert module._set(module.LC_CTYPE, b"C.utf8") == "C.utf8"
    mixed = module._set(module.LC_ALL, None)
    assert mixed.startswith("LC_CTYPE=C.utf8;LC_NUMERIC=C;") and mixed.endswith("LC_IDENTIFICATION=C")
    assert module._set(module.LC_ALL, b"C") == "C"
    assert module._set(module.LC_ALL, mixed.encode()) == mixed
    assert module._set(module.LC_ALL, b"LC_CTYPE=C") is None
    assert module._set(module.LC_ALL, b"de_DE.UTF-8") is None and module._set(99, None) is None
    assert module._set(module.LC_ALL, None) == mixed


def test_linux_takes_the_environment_for_an_empty_name(linux_locale, monkeypatch):
    module = linux_locale
    monkeypatch.setenv("LANG", "C.UTF-8")
    monkeypatch.setenv("LC_NUMERIC", "POSIX")
    assert module._set(module.LC_CTYPE, b"") == "C.UTF-8" and module._set(module.LC_NUMERIC, b"") == "C"
    assert module._language_info(module.CODESET) == "UTF-8"
    monkeypatch.setenv("LC_ALL", "ja_JP.UTF-8")
    assert module._set(module.LC_ALL, b"") is None


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"))
def test_linux_programs_need_only_the_runtime(target, tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "linux_locale.py"
    source.write_text("import locale\nprint(locale.setlocale(locale.LC_ALL, ''), locale.localeconv())\n")
    output = tmp_path / "linux_locale.ll"
    compile_python(str(source), str(output), emit_llvm_only=True, recursive_stdlib=True, backend="self",
                   ir_scaffold_mode="on", target_triple=target)
    modules = dict(part.split(" ----\n", 1) for part in output.read_text().split("; ---- module: ")[1:])
    assert {"locale", "_locale", "_locale_linux"} <= set(modules)
    assert not {"_locale_darwin", "_locale_windows"} & set(modules)
    runtime = "".join(path.read_text(encoding="utf-8") for path in (_ROOT / "pcc/runtime/py").glob("*.py"))
    for name in ("locale", "_locale", "_locale_linux"):
        for symbol in re.findall(r"^declare [^@\n]*@\"?([A-Za-z_][\w.]*)", modules[name], re.M):
            used = len(re.findall("@\"?" + re.escape(symbol) + r"\b", modules[name])) > 1
            if used and not symbol.startswith(("llvm.", "user_", "_pcc_", ".")):
                assert '"' + symbol + '"' in runtime, name + " needs " + symbol
