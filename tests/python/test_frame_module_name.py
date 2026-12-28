"""PEP 661 and sys._getframemodulename read the caller's current globals."""

from pathlib import Path
import subprocess
import sys

from tests.python.runtime_body_model import load_functions


def test_direct_globals_borrow_the_right_record_and_return_an_owned_value():
    events = []
    module = {"__name__": "caller"}
    source = {"__name__": 17}
    state = {"global_names": source}
    other = {8: None, 16: "source", 24: state}
    frame = {8: other, 16: {0: "caller"}}
    none = object()

    def read(record, offset):
        assert record is not None
        return record[offset]

    def get_attr(owner, key):
        assert owner is state
        events.append(("new", key))
        return owner[key]

    env = dict(py_frame_top=lambda: frame, load_ptr=read, _FRAME_RECORD_DESC=16,
               _FRAME_RECORD_BACK=8, _FRAME_RECORD_STATE=24, _FRAME_DESC_MODULE=0,
               global_addr=lambda key: "source", ptr_eq=lambda a, b: a == b,
               ptr_is_null=lambda obj: obj is None, cstr=str, null=lambda: None,
               py_module_attrs_dict=lambda name, create: module if name == "caller" else None,
               global_load_ptr=lambda key: none, py_obj_getattr=get_attr,
               py_incref=lambda obj: events.append(("retain", obj)),
               _tb_error=lambda text: events.append(("error", text)))
    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_exc_traceback.py"
    load_functions(path, {"_active_record", "py_frame_globals_at", "_is_source_record"},
                   env, local_helpers=False)
    lookup = env["py_frame_globals_at"]
    assert lookup(-1) is module and lookup(0) is module
    assert lookup(1) is source and lookup(50) is none
    frame[16][0] = "unavailable"
    assert lookup(0) is None
    assert events == [("retain", module), ("retain", module), ("new", "global_names"),
                      ("retain", none), ("error", "frame module namespace unavailable")]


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
    print(sys._getframemodulename(-1), sys._getframemodulename(99))
    print(sys._getframe().f_code.co_name, sys._getframe().f_back.f_code.co_name)
    ns = {"__name__": 17}
    exec("import sys\\nprint(sys._getframemodulename())", ns)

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
