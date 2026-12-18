"""An owned temporary passed to a c_ptr extern argument is released.

A c_ptr lane borrows a managed object: a callee that keeps it retains it
itself (``pcc_gc_store_ptr``). The caller therefore releases an owned
temporary such as ``f(self.attr)`` or ``f(make())`` after the call. Before
this, every such call leaked one reference. asyncio's ``Task._step`` calls
``py_await_step(task._coro, ...)``, so every task leaked its coroutine and
the coroutine's return value, about 17 KB per task returning 10 KB.
"""

import re
import subprocess

from pcc.frontends.python.pipeline import compile_python

SOURCE = '''import gc
import weakref

from pcc.extern import c_int64, c_ptr, extern

tag = extern("py_obj_type_tag", (c_ptr,), c_int64)


class Payload:
    def __init__(self) -> None:
        self.data = bytes(64)


class Holder:
    def __init__(self) -> None:
        self.item = None


def make():
    return Payload()


def attribute_temporary():
    holder = Holder()
    holder.item = Payload()
    ref = weakref.ref(holder.item)
    for _ in range(3):
        tag(holder.item)
    holder.item = None
    gc.collect()
    return ref() is None


def call_temporary():
    refs = []

    def tracked():
        payload = make()
        refs.append(weakref.ref(payload))
        return payload

    for _ in range(3):
        tag(tracked())
    gc.collect()
    return all(ref() is None for ref in refs)


def borrowed_local():
    payload = Payload()
    ref = weakref.ref(payload)
    tag(payload)
    alive = ref() is not None
    payload = None
    gc.collect()
    return alive and ref() is None


print("attribute temporary released", attribute_temporary())
print("call temporary released", call_temporary())
print("borrowed local kept then released", borrowed_local())
'''


def test_c_ptr_argument_from_attribute_is_rooted_and_released(tmp_path):
    path = tmp_path / "extern_c_ptr.py"
    output = tmp_path / "extern_c_ptr.ll"
    path.write_text('''from pcc.extern import extern, c_ptr, c_int64
tag = extern("py_obj_type_tag", (c_ptr,), c_int64)
class Holder:
    def __init__(self) -> None:
        self.item = None
def probe(holder: Holder):
    return tag(holder.item)
''')
    compile_python(str(path), str(output), emit_llvm_only=True)
    text = output.read_text()
    body = re.search(r"define [^\n]*@user_[^\n]*_probe\([^\n]*\).*?\{(.*?)\n\}", text, re.S)[1]
    call = body.index("@py_obj_type_tag(")
    # The attribute value is rooted before the foreign call...
    assert "@pcc_gc_store_root(" in body[:call]
    # ...and its root is taken back (and the owner released) after it.
    assert "@pcc_gc_take_slot(" in body[call:] or "@pcc_gc_store_root(" in body[call:]


def test_c_ptr_argument_temporaries_are_released_natively(tmp_path, pcc_runtime_archive):
    source = tmp_path / "extern_c_ptr_release.py"
    binary = tmp_path / "extern_c_ptr_release"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "attribute temporary released True\n"
        "call temporary released True\n"
        "borrowed local kept then released True\n"
    )
