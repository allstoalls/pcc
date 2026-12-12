"""Pinned original NumPy private-config probes, never synthesized results."""
import hashlib
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from pcc.backend.elf_x86_64 import emit_relocatable, link_static_executable, parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.x86_64_asm_driver import assemble_file
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.owned_runtime_c_fixture import link_c_harness, runtime_ir
from tests.python.test_freestanding_inverse_trig import TARGETS, _stock_template

ROOT = Path(__file__).resolve().parents[2]
NUMPY = ROOT / "projects/numpy-2.4.4"
LINUX_X64 = lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64", "amd64")
START = ".intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n"


def original_longdouble():
    raw = (NUMPY / "numpy/_core/meson.build").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "439a84eedc976de03dcaf5902d85bfa202a5f0238565ac44fc577435631a87bc"
    first = raw.index(b"longdouble_format = meson.get_compiler('c').run(")
    end = raw.index(b"''').stdout()", first)
    source = raw[raw.index(b"'''", first)+3:end]
    assert hashlib.sha256(source).hexdigest() == "584bd910805e07445f35966eda00d91d74cf3a71dc67433acb9a22aa6ecac182"
    return source


def owned_c(source, name, target=TARGETS[0]):
    ce = CEvaluator(target_triple=target, backend="self")
    units = ce.compile_translation_units([TranslationUnit(name, None, source)],
        use_compile_cache=False, use_system_cpp=False, frontend_opt_level=0)
    text = units[0][1]
    return text, emit_owned_object(text, target)


def runtime_object(tmp_path, name, target):
    source = ROOT / "pcc/runtime/py" / (name + ".py")
    out = tmp_path / (name + ".ll")
    runtime_ir(source, out, target)
    return emit_owned_object(out.read_text(), target)


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=LINUX_X64)
def test_original_strtoll_strtoull_stock_link(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("original mandatory stock probe invoked host tools")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    conversion = runtime_object(tmp_path, "freestanding_strtoint", TARGETS[0])
    errno = runtime_object(tmp_path, "freestanding_errno", TARGETS[0])
    symbols = parse_relocatable(conversion).symbols
    assert {"strtoll","strtoull"} <= {symbol.name for symbol in symbols if symbol.section_index}
    assert {symbol.name for symbol in symbols if symbol.name and not symbol.section_index} == {"pcc_errno_set"}
    start = emit_relocatable(assemble_file(START))
    for name in ("strtoll", "strtoull"):
        source = _stock_template().format(prefix="#include <stdlib.h>", func=name)
        (tmp_path / (name + ".c")).write_text(source)
        text, caller = owned_c(source, name + ".c")
        assert name in {symbol.name for symbol in parse_relocatable(caller).symbols if not symbol.section_index}
        image = link_static_executable([parse_relocatable(x) for x in (start,caller,conversion,errno)])
        (tmp_path / name).write_bytes(image)
        assert image.startswith(b"\x7fELF")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=LINUX_X64)
def test_original_longdouble_object_and_fprintf_abi(tmp_path, monkeypatch):
    source=original_longdouble()
    (tmp_path / "longdouble.c").write_bytes(source)
    def forbidden(*args, **kwargs):
        pytest.fail("stock longdouble object invoked host tools")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    text, obj = owned_c(source.decode(), "longdouble.c")
    (tmp_path / "longdouble.ll").write_text(text)
    (tmp_path / "longdouble.o").write_bytes(obj)
    assert "x86_fp80" in text
    assert "declare i32 @fprintf(ptr" in text and "..." in text
    parsed = parse_relocatable(obj)
    names = {symbol.name for symbol in parsed.symbols if symbol.name and not symbol.section_index}
    assert {"fprintf","stdout","memcmp"} <= names


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=LINUX_X64)
def test_original_longdouble_representation_run(tmp_path, pcc_runtime_archive):
    # No synthetic stdout/memcmp/errno provider. The ordinary whole-runtime
    # test admission checks source identity and exact no-host-cc members.
    source = tmp_path / "longdouble.c"
    source.write_bytes(original_longdouble())
    executable = tmp_path / "longdouble"
    link_c_harness(source, executable, runtime_archive=pcc_runtime_archive)
    run = subprocess.run([str(executable)], capture_output=True, timeout=20)
    (tmp_path / "stdout.bin").write_bytes(run.stdout)
    (tmp_path / "stderr.bin").write_bytes(run.stderr)
    assert (run.returncode, run.stdout, run.stderr) == (0, b"INTEL_EXTENDED_16_BYTES_LE", b"")
