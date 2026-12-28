"""PEP 661 and sys._getframemodulename read the defining function's module."""

from pathlib import Path
import subprocess
import sys

from tests.python.runtime_body_model import load_functions


def test_direct_module_query_checks_definition_and_returns_an_owned_value():
    events = []
    desc = {0: "caller", 8: "make", 40: 0, 48: "public"}
    function = {"__module__": "changed"}
    state = {"module_name": 17}
    other = {8: None, 16: "source", 24: state}
    frame = {8: other, 16: desc}
    none = object()

    def read(record, offset):
        assert record is not None
        return record[offset]

    def get_attr(owner, key):
        events.append(("new", key))
        return owner[key]

    env = dict(py_frame_top=lambda: frame, load_ptr=read, load_i64=read, _FRAME_RECORD_DESC=16,
               _FRAME_RECORD_BACK=8, _FRAME_RECORD_STATE=24, _FRAME_DESC_MODULE=0,
               _FRAME_DESC_NAME=8, _FRAME_DESC_IS_MODULE=40, _FRAME_DESC_PUBLIC_MODULE=48,
               global_addr=lambda key: "source", ptr_eq=lambda a, b: a == b,
               ptr_is_null=lambda obj: obj is None, cstr=str, null=lambda: None,
               py_module_attr_get=lambda module, name: function, py_func_definition=lambda fn: desc,
               global_load_ptr=lambda key: none, py_obj_getattr=get_attr,
               py_incref=lambda obj: events.append(("retain", obj)),
               py_decref=lambda obj: events.append(("drop", obj)), pcc_cached_name_key=str)
    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_exc_traceback.py"
    load_functions(path, {"_active_record", "py_frame_module_name_at", "_is_source_record"},
                   env, local_helpers=False)
    lookup = env["py_frame_module_name_at"]
    assert lookup(-1) == "changed"
    env["py_func_definition"] = lambda fn: None
    assert lookup(0) == "public"
    assert lookup(1) == 17 and lookup(50) is none
    assert events == [("new", "__module__"), ("drop", function), ("drop", function),
                      ("retain", "public"), ("new", "module_name"), ("retain", none)]


MODULE = """
import sys

def make():
    first = sentinel("MISSING")
    second = sentinel("MISSING", repr="custom")
    return (first is second, first.__name__, repr(second), first.__module__,
            sys._getframemodulename(), sys._getframemodulename(1))
"""

PROGRAM = """
import sys
import caller

def main():
    print(caller.make())
    caller.__name__ = "changed"
    print(caller.make())
    caller.make.__module__ = "explicit"
    print(caller.make())
    print(sys._getframemodulename(-1), sys._getframemodulename(99))
    print(sys._getframe().f_code.co_name, sys._getframe().f_back.f_code.co_name)
    ns = {"__name__": 17}
    exec("import sys\\n__name__ = 23\\nprint(sys._getframemodulename())", ns)

main()
"""


def test_native_module_names(tmp_path, python_program_compiler, pcc_runtime_archive):
    (tmp_path / "caller.py").write_text(MODULE)
    source = tmp_path / "frame_names.py"
    source.write_text(PROGRAM)
    binary = tmp_path / "frame_names"
    reference = subprocess.run([sys.executable, "-S", "-B", str(source)], cwd=tmp_path,
                               check=True, capture_output=True, timeout=15)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, timeout=15)
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, reference.stderr)
