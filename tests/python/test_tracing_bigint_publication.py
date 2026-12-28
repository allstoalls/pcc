"""Python data model 3.2.4: arbitrary integers remain live and reclaimable.

The body models check scratch-to-managed ownership. Native checks below use
the real allocator and collector rather than accepting numerical output alone.
"""

import ast
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.runtime.py import py_abi_constants as abi


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_int_core.py"


class BigintMemory:
    def __init__(self, initialized=True, fail_register=False, cell=False):
        self.memory = {}
        self.next_address = 4096
        self.events = []
        self.fail_register = fail_register
        self.cell = cell
        self.globals = {
            "pcc_gc_config_initialized": int(initialized),
        }
        self.ns = dict(vars(abi))
        self.ns.update(
            pcc_allocator_alloc_object=self.scratch,
            pcc_allocator_object_publish_fresh=self.publish,
            free=lambda obj: self.events.append(("free", obj)),
            null=lambda: 0,
            ptr_is_null=lambda obj: obj == 0,
            global_addr=lambda name: name,
            load_i32=self.load,
            store_i32=self.store,
            store_i64=self.store,
            tag_int=lambda value: (value << 1) | 1,
            pcc_gc_pointer_register=self.register,
            pcc_gc_config_ensure=self.configure,
            c_abi_export=lambda name: lambda fn: fn,
            ptr_add=lambda obj, offset: obj + offset,
            memset=self.fill,
        )
        names = {
            "py_bigint_alloc", "py_bigint_room", "py_bigint_from_i64", "py_bigint_to_pyobject",
            "py_int_new_heap", "_publish_heap_bigint", "_bigint_fits_tagged",
            "_bigint_tagged_fit_value", "_bigint_write_i64", "_load_u32", "_store_u32",
        }
        functions = [node for node in ast.parse(SOURCE.read_text()).body
                     if isinstance(node, ast.FunctionDef) and node.name in names]
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(SOURCE), "exec"), self.ns)

    def load(self, obj, offset):
        return self.globals[obj] if isinstance(obj, str) else self.memory.get(obj + offset, 0)

    def store(self, obj, offset, value):
        self.memory[obj + offset] = value

    def fill(self, obj, value, size):
        for offset in range(0, size, 4):
            self.store(obj, offset, value)

    def scratch(self, size):
        obj = self.next_address
        self.next_address += size + 64
        self.events.append(("scratch", obj, size))
        return obj

    def register(self, obj):
        self.events.append(("register", obj))
        return -1 if self.fail_register else 0

    def publish(self, obj):
        """A cell of the allocator needs no registry; a raw mapping (0) does."""
        if not self.cell:
            return 0
        self.events.append(("publish", obj))
        return -1 if self.fail_register else 1

    def configure(self):
        self.events.append(("configure",))
        self.globals["pcc_gc_config_initialized"] = 1
        return 0

    def value(self, obj):
        if obj & 1:
            return obj >> 1
        count = self.load(obj, abi.PYINTOBJECT_NDIGITS_OFFSET)
        value = sum(self.load(obj, abi.PYINTOBJECT_DIGITS_OFFSET + i * 4) << (32 * i)
                    for i in range(count))
        return value * self.load(obj, abi.PYINTOBJECT_SIGN_OFFSET)


@pytest.mark.parametrize("sign", [-1, 1])
@pytest.mark.parametrize("initialized", [False, True])
@pytest.mark.parametrize("cell", [False, True])
def test_normalized_scratch_is_published_in_place_with_a_registered_header(sign, initialized, cell):
    # The one collector never moves an object: the private buffer becomes the
    # managed object, after the collector is configured.
    model = BigintMemory(initialized=initialized, cell=cell)
    scratch = model.ns["py_bigint_alloc"](100)
    model.store(scratch, abi.PYINTOBJECT_SIGN_OFFSET, sign)
    model.store(scratch, abi.PYINTOBJECT_NDIGITS_OFFSET, 4)
    model.store(scratch, abi.PYINTOBJECT_DIGITS_OFFSET, 19)
    model.store(scratch, abi.PYINTOBJECT_DIGITS_OFFSET + 12, 1)
    result = model.ns["py_bigint_to_pyobject"](scratch)
    assert result == scratch
    assert model.value(result) == sign * ((1 << 96) + 19)
    assert model.load(result, abi.PYOBJECTHEADER_REFCOUNT_OFFSET) == 1
    assert model.load(result, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET) == abi.PY_TYPE_INT
    assert model.load(result, abi.PYOBJECTHEADER_FLAGS_OFFSET) == (0 if cell else abi.PY_FLAG_GC_MALLOC_ALLOC)
    configured = [] if initialized else [("configure",)]
    assert model.events[1:] == configured + [("publish" if cell else "register", result)]


@pytest.mark.parametrize("value", [0, -7, 1 << 62, -(1 << 63)])
def test_explicit_heap_integer_preserves_heap_identity_even_for_small_values(value):
    model = BigintMemory()
    result = model.ns["py_int_new_heap"](value)
    assert result != 0 and result & 1 == 0
    assert model.value(result) == value
    assert [event[0] for event in model.events] == ["scratch", "register"]


def test_tagged_result_discards_scratch_without_managed_allocation():
    model = BigintMemory(initialized=False)
    scratch = model.ns["py_bigint_from_i64"](-17)
    result = model.ns["py_bigint_to_pyobject"](scratch)
    assert model.value(result) == -17 and result & 1
    assert [event[0] for event in model.events] == ["scratch", "free"]


@pytest.mark.parametrize("cell", [False, True])
@pytest.mark.parametrize("constructor", ["py_bigint_to_pyobject", "py_int_new_heap"])
def test_registration_failure_frees_the_private_buffer(constructor, cell):
    model = BigintMemory(fail_register=True, cell=cell)
    if constructor == "py_int_new_heap":
        assert model.ns[constructor](1 << 62) == 0
    else:
        assert model.ns[constructor](model.ns["py_bigint_from_i64"](1 << 62)) == 0
    assert [event[0] for event in model.events] == ["scratch", "publish" if cell else "register", "free"]


VALUES = '''
def values():
    first = (1 << 120) + 19
    keep = [first, -first, first * first]
    for index in range(6):
        gc.collect()
    assert keep[0] is first
    print(keep)
'''

PROGRAM = '''import gc
from pcc.extern import extern, c_int64
probe = extern("bigint_publication_probe", (), c_int64)
remaining = extern("bigint_remaining", (), c_int64)
scrub = extern("bigint_clear_dead_stack", (), c_int64)
''' + VALUES + '''
def main():
    gc.disable()
    print(probe())
    for index in range(6):
        scrub()
        gc.collect()
    print(remaining())
    gc.enable()
    values()
main()
'''


@pytest.mark.integration
def test_published_bigints_enter_tracing_and_are_reclaimed(tmp_path, pcc_runtime_archive):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline import compile_python
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.python.test_owned_external_tls import _c_ir

    reference = subprocess.run(
        [sys.executable, "-c", "import gc\n" + VALUES + "\nvalues()"],
        capture_output=True, text=True, timeout=20,
    )
    assert reference.returncode == 0 and reference.stderr == "", reference
    fixture = Path(__file__).with_name("fixtures") / "gc_bigint_publication.c"
    harness = (fixture.read_text()
               .replace("@SIGN@", str(abi.PYINTOBJECT_SIGN_OFFSET))
               .replace("@NDIGITS@", str(abi.PYINTOBJECT_NDIGITS_OFFSET))
               .replace("@DIGITS@", str(abi.PYINTOBJECT_DIGITS_OFFSET)))
    target = host_target_triple()
    helper = tmp_path / "bigint.o"
    helper.write_bytes(emit_owned_object(_c_ir(harness, target), target))
    source = tmp_path / "bigint.py"
    source.write_text(PROGRAM)
    binary = tmp_path / "bigint"
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(pcc_runtime_archive), object_inputs=(str(helper),))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                            env=dict(os.environ, PATH="/nonexistent"))
    assert (result.returncode, result.stdout, result.stderr) == (0, "5\n0\n" + reference.stdout, "")
