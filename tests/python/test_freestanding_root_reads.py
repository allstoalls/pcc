"""Owned and borrowed fused-GC root reads preserve slot values and safepoint policy."""
import ast
import os
from pathlib import Path
import re
import subprocess

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime

ROOT = Path(__file__).resolve().parents[2]
NAMES = ("pcc_gc_load_ptr", "pcc_gc_load_borrowed_ptr")


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("slot,value", [(0, None), (100, 0), (100, 1), (100, 42)])
def test_root_reads_preserve_slot_and_value(name, slot, value):
    reads = []
    def read(source, offset):
        reads.append((source, offset))
        return value
    ns = dict(load_ptr=read, ptr_is_null=lambda p: p == 0, null=lambda: 0,
              global_addr=lambda name: name, load_i32=lambda addr, offset: 0)
    path = ROOT / "pcc/runtime/py/py_obj.py"
    node, = [node for node in ast.parse(path.read_text()).body
             if isinstance(node, ast.FunctionDef) and node.name == name]
    node.decorator_list = []
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), ns)
    assert ns[name](None, slot) == (value if slot else 0)
    assert reads == ([(slot, 0)] if slot else [])


PROBE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
int main(void) {
    PyObject *roots[2] = {NULL, NULL};
    int32_t map = 2;
    pcc_gc_frame_enter(&map, roots);
    roots[0] = py_list_new(4);
    roots[1] = py_int_from_i64(23);
    if (pcc_gc_load_ptr(NULL, &roots[0]) != roots[0]) return 2;
    if (pcc_gc_load_borrowed_ptr(NULL, &roots[0]) != roots[0]) return 3;
    if (pcc_gc_load_ptr(NULL, &roots[1]) != roots[1]) return 4;
    if (pcc_gc_load_borrowed_ptr(NULL, &roots[1]) != roots[1]) return 5;
    if (pcc_gc_load_ptr(NULL, NULL) != NULL) return 6;
    if (pcc_gc_load_borrowed_ptr(NULL, NULL) != NULL) return 7;
    pcc_gc_store_root(&roots[1], NULL);
    pcc_gc_store_root(&roots[0], NULL);
    pcc_gc_frame_leave(roots);
    puts("ROOT_READ_OK");
    return 0;
}
'''


def test_native_root_reads_preserve_immediates_and_tracked_objects(tmp_path, pcc_runtime_archive):
    source=tmp_path/"read.c";source.write_text(PROBE)
    output=tmp_path/"read"
    compile_owned_c_with_runtime(source,output,runtime_archive=pcc_runtime_archive)
    ran = subprocess.run([output], capture_output=True, text=True, timeout=20,
                         env=dict(os.environ, PATH="/nonexistent"))
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "ROOT_READ_OK\n", "")


def _reader_module_ir(pcc_runtime_archive):
    """Keep the real compiled readers and turn unrelated bodies into externs."""
    archive = Path(str(pcc_runtime_archive))
    # build_owned keeps module IR beside the archive; the test runtime cache
    # builds through the runtime Makefile, which keeps it under build_py/.
    candidates = (archive.parent / (archive.name + ".objects") / "py_obj.ll",
                  archive.parent / "build_py" / "py_obj.ll")
    path = next((candidate for candidate in candidates if candidate.is_file()), None)
    assert path is not None, f"no py_obj.ll beside {archive}"
    text = path.read_text()

    def keep_reader(match):
        body = match.group(0)
        name = body.split("@", 1)[1].split("(", 1)[0]
        if name in NAMES:
            return body
        header = body.splitlines()[0].removesuffix("{").rstrip()
        return re.sub(r"^define (?:external |internal )?", "declare ", header)

    return re.sub(r"^define [^\n]*\{\n.*?^}", keep_reader, text, flags=re.M | re.S)


def test_compiled_read_entries_preserve_stop_poll_and_protection(pcc_runtime_archive, branch_protection_on):
    from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_asm

    text = _reader_module_ir(pcc_runtime_archive)
    assembly = emit_aarch64_darwin_asm(text, optimize=True)
    for name in NAMES:
        ir_body = re.search(r"^define [^\n]*@" + name + r"\([^\n]*\{\n.*?^}",
                            text, re.M | re.S).group(0)
        assert ir_body.index("@pcc_thread_stop_requested") < ir_body.index("load ptr")
        assert "@pcc_thread_safepoint()" in ir_body
        body = re.search(r"_" + name + r":\n(.*?)(?=\n\.p2align 2|\n\.section|\Z)",
                         assembly, re.S).group(1)
        assert "paciasp" in body and "  bl _pcc_thread_safepoint" in body, body


@pytest.mark.parametrize("name", NAMES)
def test_withdrawn_checked_read_names_are_not_raw_abi(name):
    from pcc.frontends.python.codegen.runtime_abi import is_freestanding_gc_cross_object_runtime_import

    for parameters, result in (("(c_ptr,c_ptr)", "c_ptr"), ("(c_ptr,)", "c_ptr"),
                               ("(c_ptr,c_ptr)", "c_obj")):
        assert not is_freestanding_gc_cross_object_runtime_import(
            name + "_checked", parameters, result,
        )


@pytest.mark.parametrize("target,magic,machine", (
    ("x86_64-unknown-linux-gnu", b"\x7fELF", 62),
    ("aarch64-unknown-linux-gnu", b"\x7fELF", 183),
    ("x86_64-pc-windows-msvc", b"\x64\x86", None),
))
def test_root_read_ir_reaches_owned_non_darwin_objects(pcc_runtime_archive, target, magic, machine):
    import struct
    from pcc.backend.owned_object_emit import emit_owned_object

    source = re.sub(r'^target triple = "[^"\n]*"', 'target triple = "' + target + '"',
                    _reader_module_ir(pcc_runtime_archive), flags=re.M)
    data = emit_owned_object(source, target)
    assert data.startswith(magic)
    if machine is not None:
        assert struct.unpack_from("<H", data, 18)[0] == machine
