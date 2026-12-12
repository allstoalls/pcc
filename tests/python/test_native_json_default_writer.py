"""One-pass default JSON writer keeps the original native provider contract.

The golden was recorded from the unoptimized provider on the same native
runtime/compiler family, including its existing error text and recursion
boundaries. This is deliberately not a second native implementation oracle.
"""
from pathlib import Path
import importlib.util
import subprocess
import sys

PROGRAM = r'''
import json
import sys


def show(obj, sort=False, indent=None, separators=None, ensure_ascii=True, allow_nan=True):
    try:
        text = json.dumps(obj,sort_keys=sort,indent=indent,separators=separators,ensure_ascii=ensure_ascii,allow_nan=allow_nan)
        print("ok", text.encode("utf8").hex())
    except TypeError as e:
        print("type", str(e))
    except ValueError as e:
        print("value", str(e))
    except RecursionError as e:
        print("recursion", str(e))


class Custom:
    pass


class CustomKey:
    def __init__(self, name, log):
        self.name=name
        self.log=log
    def __hash__(self):
        return 7 if self.name=="a" else 8
    def __eq__(self, other):
        return self is other
    def __lt__(self, other):
        self.log.append(self.name)
        return self.name<other.name


def main():
    root={"profile":{"name":"Ada","plan":"pro"},"notifications":["Your report is ready"]}
    for sort in (False,True):
        for obj in (root,{},[],(),"",None,True,False,0,-42,2**60,1.25,float("nan"),float("inf"),{"unicode":"é🙂","control":"\x00\n\t\x7f","quote":"\"\\","nested":[{"k":"v"},(),[],1.25,2**60]}, {1:"int",False:"bool",None:"none"}, {"a":Custom()}, [Custom()]):
            show(obj,sort)
        show(root,sort,2)
        show(root,sort,None,(",",":"))
        show({"x":"é🙂"},sort,None,None,False)
        show({"x":float("nan")},sort,None,None,True,False)
    log=[]; a=CustomKey("a",log); b=CustomKey("b",log)
    show({b:1,a:2}, True)
    print("sort log",log)
    for limit in (16,24,32):
        sys.setrecursionlimit(limit)
        for depth in (1,4,8,12,20):
            tree=[];i=0
            while i<depth:
                tree=[tree];i+=1
            show(tree,True)
        cyc=[];cyc.append(cyc)
        show(cyc,True)
        show(root,True)
    sys.setrecursionlimit(1000)
    show(root,True)
main()
'''

EXPECTED = r'''ok 7b2270726f66696c65223a207b226e616d65223a2022416461222c2022706c616e223a202270726f227d2c20226e6f74696669636174696f6e73223a205b22596f7572207265706f7274206973207265616479225d7d
ok 7b7d
ok 5b5d
ok 5b5d
ok 2222
ok 6e756c6c
ok 74727565
ok 66616c7365
ok 30
ok 2d3432
ok 31313532393231353034363036383436393736
ok 312e3235
ok 4e614e
ok 496e66696e697479
ok 7b22756e69636f6465223a20225c75303065395c75643833645c7564653432222c2022636f6e74726f6c223a20225c75303030305c6e5c745c7530303766222c202271756f7465223a20225c225c5c222c20226e6573746564223a205b7b226b223a202276227d2c205b5d2c205b5d2c20312e32352c20313135323932313530343630363834363937365d7d
ok 7b2231223a2022696e74222c202266616c7365223a2022626f6f6c222c20226e756c6c223a20226e6f6e65227d
type json.dumps: unsupported type Custom
type json.dumps: unsupported type Custom
ok 7b0a20202270726f66696c65223a207b0a20202020226e616d65223a2022416461222c0a2020202022706c616e223a202270726f220a20207d2c0a2020226e6f74696669636174696f6e73223a205b0a2020202022596f7572207265706f7274206973207265616479220a20205d0a7d
ok 7b2270726f66696c65223a7b226e616d65223a22416461222c22706c616e223a2270726f227d2c226e6f74696669636174696f6e73223a5b22596f7572207265706f7274206973207265616479225d7d
ok 7b2278223a2022c3a9f09f9982227d
value Out of range float values are not JSON compliant
ok 7b226e6f74696669636174696f6e73223a205b22596f7572207265706f7274206973207265616479225d2c202270726f66696c65223a207b226e616d65223a2022416461222c2022706c616e223a202270726f227d7d
ok 7b7d
ok 5b5d
ok 5b5d
ok 2222
ok 6e756c6c
ok 74727565
ok 66616c7365
ok 30
ok 2d3432
ok 31313532393231353034363036383436393736
ok 312e3235
ok 4e614e
ok 496e66696e697479
ok 7b22636f6e74726f6c223a20225c75303030305c6e5c745c7530303766222c20226e6573746564223a205b7b226b223a202276227d2c205b5d2c205b5d2c20312e32352c20313135323932313530343630363834363937365d2c202271756f7465223a20225c225c5c222c2022756e69636f6465223a20225c75303065395c75643833645c7564653432227d
type '<' not supported between instances of 'NoneType' and 'bool'
type json.dumps: unsupported type Custom
type json.dumps: unsupported type Custom
ok 7b0a2020226e6f74696669636174696f6e73223a205b0a2020202022596f7572207265706f7274206973207265616479220a20205d2c0a20202270726f66696c65223a207b0a20202020226e616d65223a2022416461222c0a2020202022706c616e223a202270726f220a20207d0a7d
ok 7b226e6f74696669636174696f6e73223a5b22596f7572207265706f7274206973207265616479225d2c2270726f66696c65223a7b226e616d65223a22416461222c22706c616e223a2270726f227d7d
ok 7b2278223a2022c3a9f09f9982227d
value Out of range float values are not JSON compliant
type keys must be str, int, float, bool or None, not CustomKey
sort log ['a']
ok 5b5b5d5d
ok 5b5b5b5b5b5d5d5d5d5d
recursion maximum recursion depth exceeded
recursion maximum recursion depth exceeded
recursion maximum recursion depth exceeded
recursion maximum recursion depth exceeded
ok 7b226e6f74696669636174696f6e73223a205b22596f7572207265706f7274206973207265616479225d2c202270726f66696c65223a207b226e616d65223a2022416461222c2022706c616e223a202270726f227d7d
ok 5b5b5d5d
ok 5b5b5b5b5b5d5d5d5d5d
ok 5b5b5b5b5b5b5b5b5b5d5d5d5d5d5d5d5d5d
recursion maximum recursion depth exceeded
recursion maximum recursion depth exceeded
recursion maximum recursion depth exceeded
ok 7b226e6f74696669636174696f6e73223a205b22596f7572207265706f7274206973207265616479225d2c202270726f66696c65223a207b226e616d65223a2022416461222c2022706c616e223a202270726f227d7d
ok 5b5b5d5d
ok 5b5b5b5b5b5d5d5d5d5d
ok 5b5b5b5b5b5b5b5b5b5d5d5d5d5d5d5d5d5d
ok 5b5b5b5b5b5b5b5b5b5b5b5b5b5d5d5d5d5d5d5d5d5d5d5d5d5d
recursion maximum recursion depth exceeded
recursion maximum recursion depth exceeded
ok 7b226e6f74696669636174696f6e73223a205b22596f7572207265706f7274206973207265616479225d2c202270726f66696c65223a207b226e616d65223a2022416461222c2022706c616e223a202270726f227d7d
ok 7b226e6f74696669636174696f6e73223a205b22596f7572207265706f7274206973207265616479225d2c202270726f66696c65223a207b226e616d65223a2022416461222c2022706c616e223a202270726f227d7d
'''

def test_native_default_writer_preserves_errors_callbacks_and_recursion(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "json_default_writer_probe.py"
    source.write_text(PROGRAM, encoding="utf-8")
    output = tmp_path / "json_default_writer_probe"
    python_program_compiler(
        str(source), str(output), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, EXPECTED, "")


def test_host_subclass_hooks_stay_on_original_provider():
    provider_path = Path(__file__).resolve().parents[2] / "pcc/stdlib/json.py"
    spec = importlib.util.spec_from_file_location("pcc_json_default_provider", provider_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Observed(str):
        def __new__(cls, value):
            result = str.__new__(cls, value)
            result.events = []
            return result

        def isascii(self):
            self.events.append("ascii")
            return super().isascii()

        def isprintable(self):
            self.events.append("printable")
            return super().isprintable()

        def __contains__(self, char):
            self.events.append(char)
            return super().__contains__(char)

    value = Observed("plain")
    assert module.dumps({"x": value}, sort_keys=True) == '{"x": "plain"}'
    assert value.events == ["ascii", "printable", '"', "\\"]


MUTATION_PROGRAM = r'''
import json

events=[]
parent=[]
parent_dict={}
mode=[]

class MutatingText(str):
    def __iter__(self):
        events.append("iter")
        if mode[0] == "list":
            parent.append("tail")
        else:
            parent_dict["late"] = "added"
        return iter(["x"])
    def isascii(self):
        events.append("ascii")
        return False
    def isprintable(self):
        events.append("printable")
        return True
    def __contains__(self, value):
        events.append(value)
        return False

class FailingText(str):
    def __iter__(self):
        events.append("failing")
        raise ValueError("custom string failure")


def main():
    mode.append("list")
    parent.append(MutatingText("hello"))
    print(type(parent[0]) is str, isinstance(parent[0],str))
    try:
        print(json.dumps(parent), events, len(parent))
    except Exception as err:
        print(type(err).__name__,str(err),events,len(parent))
    events.clear();mode[0]="dict"
    parent_dict["x"]=MutatingText("value")
    try:
        print(json.dumps(parent_dict,sort_keys=True),events,sorted(parent_dict))
    except Exception as err:
        print(type(err).__name__,str(err),events,sorted(parent_dict))
    events.clear()
    try:
        print(json.dumps(["before",FailingText("x"),"after"]))
    except Exception as err:
        print(type(err).__name__,str(err),events)
    print(json.dumps({"ok":True}))
main()
'''

# The original provider's output for this program, as the interpreted
# provider prints it: _encode_str asks the subclass's isascii() first (see
# test_host_subclass_hooks_stay_on_original_provider), so MutatingText logs
# "ascii" before "iter", and FailingText inherits isascii()/isprintable() and
# takes the whole-string path without iterating.  The earlier pin (no
# "ascii", a ValueError from FailingText) recorded compiled code that did not
# dispatch isascii() to the subclass override.
MUTATION_EXPECTED = r'''False True
["x", "tail"] ['ascii', 'iter'] 2
{"x": "x"} ['ascii', 'iter'] ['late', 'x']
["before", "x", "after"]
{"ok": true}
'''

def test_mutation_expectation_is_the_interpreted_provider_output(monkeypatch, capsys):
    provider_path = Path(__file__).resolve().parents[2] / "pcc/stdlib/json.py"
    spec = importlib.util.spec_from_file_location("pcc_json_mutation_provider", provider_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setitem(sys.modules, "json", module)
    exec(compile(MUTATION_PROGRAM, "json_default_mutation", "exec"), {"__name__": "__main__"})
    assert capsys.readouterr().out == MUTATION_EXPECTED


def test_native_default_writer_keeps_live_list_and_dict_snapshot_callbacks(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "json_default_mutation.py"
    source.write_text(MUTATION_PROGRAM, encoding="utf-8")
    output = tmp_path / "json_default_mutation"
    python_program_compiler(
        str(source), str(output), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, MUTATION_EXPECTED, "")


def test_default_writer_does_not_publish_more_args_after_pending_error():
    # The runtime tuple setter is void-returning. Its existing sorted owner
    # checks TLS after each item; the writer must likewise avoid entering a
    # later store once an earlier store established an exception.
    import ast

    runtime = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_json_runtime.py"
    module = ast.parse(runtime.read_text(encoding="utf-8"))
    helper = next(node for node in module.body
                  if isinstance(node, ast.FunctionDef) and node.name == "_default_json_arg")
    pending = [False]
    writes = []

    def store(tuple_obj, index, value):
        writes.append((tuple_obj, index, value))
        pending[0] = True

    ns = {"py_err_occurred": lambda: int(pending[0]),
          "load_ptr": lambda ctx, offset: "args",
          "py_tuple_set_item": store}
    exec(compile(ast.Module(body=[helper], type_ignores=[]), str(runtime), "exec"), ns)
    ns["_default_json_arg"]("context", 0, "first")
    ns["_default_json_arg"]("context", 1, "second")
    assert writes == [("args", 0, "first")]
    assert pending == [True]


def test_default_writer_utf8_validation_is_conservative():
    import ast

    runtime = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_json_runtime.py"
    module = ast.parse(runtime.read_text(encoding="utf-8"))
    helper = next(node for node in module.body if isinstance(node, ast.FunctionDef)
                  and node.name == "_default_json_utf8_scalar")
    ns = {"_byte_at": lambda data, index: data[index],
          "store_i64": lambda out, offset, value: out.__setitem__(0, value)}
    exec(compile(ast.Module(body=[helper], type_ignores=[]), str(runtime), "exec"), ns)
    decode = ns["_default_json_utf8_scalar"]
    for point in (0, 127, 128, 0x7ff, 0x800, 0xd7ff, 0xd800, 0xdfff,
                  0xe000, 0xffff, 0x10000, 0x10ffff):
        data = chr(point).encode("utf-8", "surrogatepass")
        out = [-1]
        assert decode(data, len(data), 0, out) == len(data)
        assert out == [point]
    for data in (b"\x80", b"\xc0\x80", b"\xc2", b"\xc2A", b"\xe0\x80\x80",
                 b"\xe2\x82", b"\xe2A\x80", b"\xf0\x80\x80\x80",
                 b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80"):
        out = [-1]
        assert decode(data, len(data), 0, out) == 0
        assert out == [-1]


UNICODE_PROGRAM = r'''
import json
values=("", "\u0000", "\u001f", "\u0020", "\u007e", "\u007f", "\u0080", "\u07ff", "\u0800", "\ud7ff", "\ud800", "\udfff", "\ue000", "\uffff", "\U00010000", "\U0010ffff", '"\\', "\b\f\n\r\t", "aé🙂z")
for value in values:
    print(json.dumps([value]).encode("utf8").hex())
    print(json.dumps({value:value},sort_keys=True).encode("utf8").hex())
'''

UNICODE_EXPECTED = r'''5b22225d
7b22223a2022227d
5b225c7530303030225d
7b225c7530303030223a20225c7530303030227d
5b225c7530303166225d
7b225c7530303166223a20225c7530303166227d
5b2220225d
7b2220223a202220227d
5b227e225d
7b227e223a20227e227d
5b225c7530303766225d
7b225c7530303766223a20225c7530303766227d
5b225c7530303830225d
7b225c7530303830223a20225c7530303830227d
5b225c7530376666225d
7b225c7530376666223a20225c7530376666227d
5b225c7530383030225d
7b225c7530383030223a20225c7530383030227d
5b225c7564376666225d
7b225c7564376666223a20225c7564376666227d
5b225c7564383030225d
7b225c7564383030223a20225c7564383030227d
5b225c7564666666225d
7b225c7564666666223a20225c7564666666227d
5b225c7565303030225d
7b225c7565303030223a20225c7565303030227d
5b225c7566666666225d
7b225c7566666666223a20225c7566666666227d
5b225c75643830305c7564633030225d
7b225c75643830305c7564633030223a20225c75643830305c7564633030227d
5b225c75646266665c7564666666225d
7b225c75646266665c7564666666223a20225c75646266665c7564666666227d
5b225c225c5c225d
7b225c225c5c223a20225c225c5c227d
5b225c625c665c6e5c725c74225d
7b225c625c665c6e5c725c74223a20225c625c665c6e5c725c74227d
5b22615c75303065395c75643833645c75646534327a225d
7b22615c75303065395c75643833645c75646534327a223a2022615c75303065395c75643833645c75646534327a227d
'''

def test_native_default_writer_keeps_unicode_escape_boundaries(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "json_default_unicode.py"
    source.write_text(UNICODE_PROGRAM, encoding="utf-8")
    output = tmp_path / "json_default_unicode"
    python_program_compiler(
        str(source), str(output), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, UNICODE_EXPECTED, "")
