"""Calls through a live ``from m import f`` binding reach ``f`` directly.

A module-level imported name is a live binding owned by the module
namespace, so its calls went through the generic callable protocol: a module
attribute lookup, an argument tuple, a merged keyword dict and
``py_obj_call_slots`` before the provider's adapter unpacked them again.
That protocol was about a third of a pcc1 worker in the x86 assembler's
``encode_instruction`` calls. The callee is still read first, as Python
requires, but while it is the provider's plain function object the already
evaluated arguments feed its native body; a rebound name takes the dynamic
call with the same argument values.
"""

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.type_infer import infer_module


PROVIDER = '''def enc(line, *, pc, labels=None, section="text"):
    extra = 0 if labels is None else len(labels)
    return len(line) + pc + extra + len(section)


def pos(line, pc):
    return len(line) + pc


def other(line, pc):
    return -pc


def describe(value):
    return "value=" + str(value)


def flag(value: int) -> bool:
    return value > 2


def half(value: int) -> float:
    return value / 2


def note(items: list) -> None:
    items.append(1)


def fail(value):
    raise ValueError("bad " + str(value))
'''

MAIN = '''from sicall_prov import describe, enc, fail, flag, half, note, other, pos


def use_kw(line):
    return enc(line, pc=3, labels={"a": 1})


def use_default(line):
    return enc(line, pc=2)


def use_pos(line):
    return pos(line, 3)


def rebind_then(value):
    globals()["pos"] = other
    return value


def gen():
    yield pos("abc", 1)


def main():
    total = 0
    index = 0
    while index < 1000:
        total += use_kw("ab") + use_default("x") + use_pos("abc")
        index += 1
    print(total)
    print(describe(total))
    print(flag(3), flag(1), half(5))
    items = []
    note(items)
    print(items, note(items))
    try:
        fail(4)
    except ValueError as exc:
        print("caught", exc)
    print(list(gen()))
    print(pos("ab", rebind_then(2)))
    print(use_pos("abc"))
    print(use_kw("ab"), use_default("x"))
    del globals()["pos"]
    try:
        use_pos("a")
    except NameError:
        print("unbound")


main()
'''

# Scalar and void results are boxed; an argument that rebinds the name
# leaves the callee evaluated before it; a generator body keeps the
# dynamic call; a deleted binding raises NameError.
EXPECTED = "23000\nvalue=23000\nTrue False 2.5\n[1, 1] None\ncaught bad 4\n[4]\n4\n-3\n10 7\nunbound\n"


def _write(tmp_path):
    (tmp_path / "sicall_prov.py").write_text(PROVIDER)
    main = tmp_path / "sicall_main.py"
    main.write_text(MAIN)
    return main


def _function_body(text, suffix):
    match = re.search(r"^define [^\n]*@(user_\w*" + suffix + r")\(.*?^}", text, re.M | re.S)
    assert match, suffix
    return match.group(0)


def _main_ir(tmp_path):
    _write(tmp_path)
    paths = [str(tmp_path / "sicall_prov.py"), str(tmp_path / "sicall_main.py")]
    modules, exports, derived = build_closed_world_context(paths, ["sicall_prov", "sicall_main"])
    module = next(module for module in modules if module.name == "sicall_main")
    external = {name: value for name, value in exports.items() if name != module.name}
    typed = infer_module(module, external_exports=external, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen._native_module_exports = exports
    codegen._sibling_module_inits = tuple(external)
    return str(codegen.generate(typed))


def test_live_import_calls_guard_a_direct_native_call(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    text = _main_ir(tmp_path)
    for function, callee in (("use_kw", "enc"), ("use_default", "enc"), ("use_pos", "pos")):
        body = _function_body(text, function)
        assert "@py_func_slot_has_native_entry(" in body, function
        assert re.search(r"call [^\n]*@user_sicall_prov_" + callee + r"\(", body), function
        # The rebound name still has its dynamic call.
        assert "@py_obj_call_slots(" in body, function
        assert "@user_sicall_prov_" + callee + "_native_adapter" in body, function


def test_cpython_reference_output(tmp_path):
    main = _write(tmp_path)
    result = subprocess.run([sys.executable, str(main)], cwd=tmp_path, capture_output=True,
                            text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout == EXPECTED


@pytest.mark.integration
def test_live_import_calls_native(tmp_path, pcc_runtime_archive):
    main = _write(tmp_path)
    output = tmp_path / "sicall_main"
    compile_python(str(main), str(output), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for gc in (0,):
        environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false",
                           PCC_HOST_PCC="/usr/bin/false", PCC_GC_BACKEND=str(gc))
        environment.pop("LC_ALL", None)
        result = subprocess.run([str(output)], env=environment, capture_output=True,
                                text=True, timeout=20)
        assert (result.returncode, result.stdout, result.stderr) == (
            0, EXPECTED, ""), gc


STOPPED_PROVIDER = '''import sicall_missing_module


def stopped(value):
    return value + 1
'''

STOPPED_MAIN = '''from sicall_stopped import stopped


def use(value):
    return stopped(value)
'''


def test_exported_function_adapter_exists_when_module_execution_stops_early(tmp_path, monkeypatch):
    # Importers may reference the adapter even though this module's top
    # raises ImportError before the def runs; the link must still succeed.
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    from pcc.frontends.python.pipeline_closed_world import _closed_world_function_object_exports

    (tmp_path / "sicall_stopped.py").write_text(STOPPED_PROVIDER)
    (tmp_path / "sicall_stopped_main.py").write_text(STOPPED_MAIN)
    paths = [str(tmp_path / "sicall_stopped.py"), str(tmp_path / "sicall_stopped_main.py")]
    names = ["sicall_stopped", "sicall_stopped_main"]
    modules, exports, derived = build_closed_world_context(paths, names)
    assert exports["sicall_stopped"]["stopped"]["needs_object"]
    module = next(module for module in modules if module.name == "sicall_stopped")
    external = {name: value for name, value in exports.items() if name != module.name}
    typed = infer_module(module, external_exports=external, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen._skip_program_main = True
    codegen._native_module_exports = external
    codegen._sibling_module_inits = tuple(external)
    codegen._native_function_object_exports = _closed_world_function_object_exports(exports, module.name)
    text = str(codegen.generate(typed))
    top = re.search(r"^define [^\n]*@_pcc_py_module_top_sicall_stopped\(.*?^}", text, re.M | re.S).group(0)
    # A missing module raises ModuleNotFoundError, an ImportError subclass.
    from pcc.frontends.python.codegen.builtin_exceptions import BUILTIN_EXC_TAG
    tag = BUILTIN_EXC_TAG["ModuleNotFoundError"]
    assert f"@py_exc_new(i64 {tag}," in top and "pcc.def.binding.publish" not in top
    assert re.search(r"^define [^\n]*@user_sicall_stopped_stopped_native_adapter\(", text, re.M)


VALUECLASS_PROVIDER = '''def valueclass(cls):
    return cls


@valueclass
class Pair:
    first: int
    second: int


@valueclass
class Other:
    first: int
    second: int


@valueclass
class Managed:
    name: str
    code: int


def make(x: int, y: int) -> Pair:
    if x < 0:
        raise ValueError("negative")
    return Pair(x, y)


def alternate(x: int, y: int) -> Pair:
    return Pair(x + 10, y + 20)


def wrong_tuple(x: int, y: int):
    return (x, y)


def wrong_class(x: int, y: int) -> Other:
    return Other(x, y)


def defaulted(x: int, y: int = 2) -> Pair:
    return Pair(x, y)


def relay(pair: Pair) -> Pair:
    return pair


def managed(x: int) -> Managed:
    return Managed("owned", x)
'''

VALUECLASS_MAIN = '''from sicall_value_prov import (
    Pair, Other, Managed, make, make as original_make, alternate,
    wrong_tuple, wrong_class, defaulted, relay, managed,
)

events = []


def use_typed(x: int, y: int) -> int:
    result: Pair = make(x, y)
    return result.first * 100 + result.second


def use_boxed(x: int, y: int) -> object:
    return make(x, y)


def use_inferred(x: int, y: int) -> int:
    result = make(x, y)
    return result.first


def use_object_assignment(x: int, y: int) -> object:
    result: object = make(x, y)
    return result


def use_default() -> int:
    result: Pair = defaulted(1)
    return result.second


def use_relay(pair: Pair) -> int:
    result: Pair = relay(pair)
    return result.first


def use_managed(x: int) -> int:
    result: Managed = managed(x)
    return result.code


def switch(x: int) -> int:
    events.append(x)
    globals()["make"] = alternate
    return x


def touch(y: int) -> int:
    events.append(y)
    return y


def use_rebind() -> int:
    result: Pair = make(switch(3), touch(4))
    return result.first * 100 + result.second


def main():
    print(use_typed(1, 2))
    print(use_rebind(), events)
    print(use_typed(1, 2))
    print(use_default(), use_relay(Pair(5, 6)), use_managed(7))
    globals()["make"] = wrong_tuple
    try:
        use_typed(1, 2)
    except TypeError:
        print("tuple rejected")
    globals()["make"] = wrong_class
    try:
        use_typed(1, 2)
    except TypeError:
        print("wrong class rejected")
    globals()["make"] = original_make
    try:
        use_typed(-1, 2)
    except ValueError as exc:
        print("caught", exc)
    del globals()["make"]
    try:
        use_typed(1, 2)
    except NameError:
        print("unbound")


main()
'''

VALUECLASS_EXPECTED = (
    "102\n304 [3, 4]\n1122\n2 5 7\n"
    "tuple rejected\nwrong class rejected\n"
    "caught negative\nunbound\n"
)


def _write_valueclass_import(tmp_path):
    (tmp_path / "sicall_value_prov.py").write_text(VALUECLASS_PROVIDER)
    main = tmp_path / "sicall_value_main.py"
    main.write_text(VALUECLASS_MAIN)
    return main


def _valueclass_import_ir(tmp_path, extra_source=""):
    main = _write_valueclass_import(tmp_path)
    if extra_source:
        main.write_text(VALUECLASS_MAIN + extra_source)
    paths = [str(tmp_path / "sicall_value_prov.py"), str(tmp_path / "sicall_value_main.py")]
    names = ["sicall_value_prov", "sicall_value_main"]
    modules, exports, derived = build_closed_world_context(paths, names)
    assert exports[names[0]]["make"]["needs_object"]
    module = next(module for module in modules if module.name == names[1])
    external = {name: value for name, value in exports.items() if name != module.name}
    typed = infer_module(module, external_exports=external, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen._native_module_exports = exports
    codegen._sibling_module_inits = tuple(external)
    return str(codegen.generate(typed))


def test_live_import_pointer_free_valueclass_result_keeps_guard_and_dynamic_projection(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    text = _valueclass_import_ir(tmp_path)
    for name in ("use_typed", "use_rebind"):
        body = _function_body(text, name)
        assert "@py_func_slot_has_native_entry(" in body, name
        assert "@user_sicall_value_prov_make_native_adapter" in body, name
        assert re.search(r"call \{ i64, i64 \}[^\n]*@user_sicall_value_prov_make\(", body), name
        assert "@py_obj_call_slots(" in body, name
        assert "make.import.payload.dynamic" in body, name
        assert "make.import.payload.done" in body, name
        assert "@py_valuebox_get_field(" in body, name
        assert "@py_obj_isinstance(" in body, name
    # Only the explicitly annotated local consumer may opt into the raw
    # result. Preserve object returns/assignments, inferred intermediates,
    # defaults and managed leaves. The exact typed formal/result shape of
    # use_relay is now independently admitted by the combined ABI proof.
    relay = _function_body(text, "use_relay")
    assert "@py_func_slot_has_native_entry(" in relay
    assert re.search(r"call \{ i64, i64 \}[^\n]*@user_sicall_value_prov_relay\(\{ i64, i64 \}", relay)
    assert "relay.import.payload.arg" in relay and "relay.import.payload.dynamic" in relay
    assert "@py_obj_call_slots(" in relay and "@py_obj_isinstance(" in relay
    for name in ("use_boxed", "use_inferred", "use_object_assignment",
                 "use_default", "use_managed"):
        body = _function_body(text, name)
        assert ".import.payload.dynamic" not in body, name
    assert "strict.nolib.stub" not in text

    # The frontend already rejects a different declared class even when its
    # layout happens to match. Preserve that stronger static rejection.
    from pcc.frontends.python.types import PyFrontendError
    wrong = tmp_path / "wrong_target"
    wrong.mkdir()
    with pytest.raises(PyFrontendError, match="cannot assign value of type 'Pair'.*'Other'"):
        _valueclass_import_ir(wrong, """
def use_wrong_target(x: int, y: int) -> int:
    result: Other = make(x, y)
    return result.first
""")


@pytest.mark.integration
def test_live_import_pointer_free_valueclass_result_native(tmp_path, pcc_runtime_archive):
    main = _write_valueclass_import(tmp_path)
    output = tmp_path / "sicall_value_main"
    compile_python(str(main), str(output), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false",
                       PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(output)], env=environment, capture_output=True,
                            text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, VALUECLASS_EXPECTED, "")


ARGUMENT_PROVIDER = VALUECLASS_PROVIDER + """
def score(pair: Pair, n: int) -> int:
    if n < 0:
        raise ValueError("negative score")
    return pair.first * 100 + pair.second * 10 + n


def alternate_score(pair: Pair, n: int) -> int:
    return pair.first * 1000 + pair.second * 100 + n


def managed_score(value: Managed, n: int) -> int:
    return value.code + n


def default_score(pair: Pair, n: int = 2) -> int:
    return pair.first + n


def keyword_score(pair: Pair, n: int = 2, *, flag: bool = False) -> int:
    return pair.first + n if flag else pair.second + n


def other_keyword_score(pair: Pair, n: int = 40, *, flag: bool = True) -> int:
    return pair.first + n if flag else pair.second + n


def mutable_score(pair: Pair, values=[]) -> int:
    return pair.first + len(values)
"""

ARGUMENT_MAIN = """
from sicall_value_prov import (
    Pair, Managed, score, score as original_score,
    alternate_score, managed_score, default_score, relay,
    keyword_score, other_keyword_score, mutable_score,
)

events = []


def use_formal(pair: Pair, n: int) -> int:
    return score(pair, n)


def use_local(x: int, y: int, n: int) -> int:
    pair: Pair = Pair(x, y)
    return score(pair, n)


def use_inferred_arg(x: int, y: int, n: int) -> int:
    pair = Pair(x, y)
    return score(pair, n)


def use_object_arg(x: int, y: int, n: int) -> int:
    pair: object = Pair(x, y)
    return score(pair, n)


def use_managed_arg(value: Managed, n: int) -> int:
    return managed_score(value, n)


def use_default_arg(pair: Pair) -> int:
    return default_score(pair)


def use_keyword_arg(pair: Pair) -> int:
    return keyword_score(flag=True, pair=pair)


def use_mutable_arg(pair: Pair) -> int:
    return mutable_score(pair)


def use_aggregate_result_arg(pair: Pair) -> int:
    result: Pair = relay(pair)
    return result.first


def switch(n: int) -> int:
    events.append(n)
    globals()["score"] = alternate_score
    return n


def use_rebind_arg() -> int:
    pair: Pair = Pair(3, 4)
    return score(pair, switch(5))


def use_snapshot_arg() -> int:
    pair: Pair = Pair(6, 7)
    # Later operand stores a new value into the same lexical slot. The
    # earlier argument must retain the value observed at its source position.
    return score(pair, (pair := Pair(8, 9)).first)


def main():
    print(use_formal(Pair(1, 2), 3))
    print(use_local(1, 2, 3))
    print(use_inferred_arg(1, 2, 3), use_object_arg(1, 2, 3))
    print(use_managed_arg(Managed("owned", 7), 2), use_default_arg(Pair(4, 5)))
    print(use_keyword_arg(Pair(4, 5)), use_mutable_arg(Pair(4, 5)))
    globals()["keyword_score"] = other_keyword_score
    print(use_keyword_arg(Pair(4, 5)))
    print(use_rebind_arg(), events)
    print(use_local(1, 2, 3))
    print(use_snapshot_arg())
    globals()["score"] = original_score
    print(use_snapshot_arg())
    try:
        use_local(1, 2, -1)
    except ValueError as exc:
        print("caught", exc)
    del globals()["score"]
    try:
        use_rebind_arg()
    except NameError:
        print("unbound", events)


main()
"""

ARGUMENT_EXPECTED = (
    "123\n123\n123 123\n9 6\n6 4\n44\n345 [5]\n1203\n6708\n678\n"
    "caught negative score\nunbound [5]\n"
)


def _write_valueclass_argument_import(tmp_path):
    (tmp_path / "sicall_value_prov.py").write_text(ARGUMENT_PROVIDER)
    main = tmp_path / "sicall_value_args_main.py"
    main.write_text(ARGUMENT_MAIN)
    return main


def test_live_import_pointer_free_valueclass_arguments_keep_snapshot_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    main = _write_valueclass_argument_import(tmp_path)
    paths = [str(tmp_path / "sicall_value_prov.py"), str(main)]
    names = ["sicall_value_prov", "sicall_value_args_main"]
    modules, exports, derived = build_closed_world_context(paths, names)
    assert exports[names[0]]["score"]["needs_object"]
    module = next(module for module in modules if module.name == names[1])
    external = {name: value for name, value in exports.items() if name != module.name}
    typed = infer_module(module, external_exports=external, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen._native_module_exports = exports
    codegen._sibling_module_inits = tuple(external)
    text = str(codegen.generate(typed))
    for name in ("use_formal", "use_local", "use_rebind_arg", "use_snapshot_arg"):
        body = _function_body(text, name)
        assert "@py_func_slot_has_native_entry(" in body, name
        assert re.search(r"call [^\n]*@user_sicall_value_prov_score\(\{ i64, i64 \}", body), name
        assert "@py_obj_call_slots(" in body, name
        assert "score.import.payload.arg" in body, name
        assert "@py_valuebox_new(" in body, name
        # Snapshot before the late guard, materialization only in its
        # dynamic branch. Both direct and fallback share argument effects.
        assert re.search(r"store \{ i64, i64 \}[^\n]*score\.import\.payload\.arg", body)
        guard = body.index("@py_func_slot_has_native_entry(")
        assert body.index("score.import.payload.arg.value") < guard
        fallback = body.index("score.import.payload.arg.box", guard)
        assert guard < fallback < body.index("@py_valuebox_new(", fallback)
    combined = _function_body(text, "use_aggregate_result_arg")
    assert "@py_func_slot_has_native_entry(" in combined
    assert re.search(r"call \{ i64, i64 \}[^\n]*@user_sicall_value_prov_relay\(\{ i64, i64 \}", combined)
    assert "relay.import.payload.arg" in combined and "relay.import.payload.dynamic" in combined
    assert "@py_obj_call_slots(" in combined and "@py_obj_isinstance(" in combined
    for name, target in (("use_default_arg", "default_score"), ("use_keyword_arg", "keyword_score")):
        body = _function_body(text, name)
        assert "@user_sicall_value_prov_" + target + "({ i64, i64 }" in body
        assert body.index(".import.payload.arg.value") < body.index("@py_func_slot_has_native_entry(")
        assert body.index(".import.dynamic.") < body.index("@py_valuebox_new(")
        assert "@py_obj_call_slots(" in body
    for name in ("use_inferred_arg", "use_object_arg", "use_managed_arg",
                 "use_mutable_arg"):
        assert ".import.payload.arg" not in _function_body(text, name), name
    assert "strict.nolib.stub" not in text


@pytest.mark.integration
def test_live_import_pointer_free_valueclass_arguments_native(tmp_path, pcc_runtime_archive):
    main = _write_valueclass_argument_import(tmp_path)
    output = tmp_path / "sicall_value_args_main"
    compile_python(str(main), str(output), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false",
                       PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(output)], env=environment, capture_output=True,
                            text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, ARGUMENT_EXPECTED, "")


COMBINED_PROVIDER = ARGUMENT_PROVIDER + """
def transform(pair: Pair, n: int) -> Pair:
    if n < 0:
        raise ValueError("negative transform")
    return Pair(pair.first + n, pair.second)


def alternate_transform(pair: Pair, n: int) -> Pair:
    return Pair(pair.first + 10 * n, pair.second + 20)


def bad_tuple_transform(pair: Pair, n: int):
    return (pair.first, n)


def bad_class_transform(pair: Pair, n: int) -> Other:
    return Other(pair.first, n)


def managed_transform(value: Managed, n: int) -> Pair:
    return Pair(value.code, n)


def transform_default(pair: Pair, n: int = 2) -> Pair:
    return Pair(pair.first + n, pair.second)
"""

COMBINED_MAIN = """
from sicall_value_prov import (
    Pair, Managed, transform, transform as original_transform,
    alternate_transform, bad_tuple_transform, bad_class_transform,
    managed_transform, transform_default,
)

events = []


def use_combined_formal(pair: Pair, n: int) -> int:
    result: Pair = transform(pair, n)
    return result.first * 100 + result.second


def use_combined_local(x: int, y: int, n: int) -> int:
    pair: Pair = Pair(x, y)
    result: Pair = transform(pair, n)
    return result.first * 100 + result.second


def use_combined_inferred_arg(x: int, y: int, n: int) -> int:
    pair = Pair(x, y)
    result: Pair = transform(pair, n)
    return result.first


def use_combined_object_arg(x: int, y: int, n: int) -> int:
    pair: object = Pair(x, y)
    result: Pair = transform(pair, n)
    return result.first


def use_combined_inferred_result(pair: Pair) -> int:
    result = transform(pair, 2)
    return result.first


def use_combined_object_result(pair: Pair) -> object:
    result: object = transform(pair, 2)
    return result


def use_combined_boxed_return(pair: Pair) -> object:
    return transform(pair, 2)


def use_combined_managed(value: Managed) -> int:
    result: Pair = managed_transform(value, 2)
    return result.first


def use_combined_default(pair: Pair) -> int:
    result: Pair = transform_default(pair)
    return result.first


def use_combined_keyword(pair: Pair) -> int:
    result: Pair = transform(pair=pair, n=2)
    return result.first


def switch(n: int) -> int:
    events.append(n)
    globals()["transform"] = alternate_transform
    return n


def use_combined_rebind() -> int:
    pair: Pair = Pair(3, 4)
    result: Pair = transform(pair, switch(5))
    return result.first * 100 + result.second


def use_combined_snapshot() -> int:
    pair: Pair = Pair(6, 7)
    result: Pair = transform(pair, (pair := Pair(8, 9)).first)
    return result.first * 100 + result.second


def main():
    print(use_combined_formal(Pair(1, 2), 3))
    print(use_combined_local(1, 2, 3))
    print(use_combined_inferred_arg(1, 2, 3), use_combined_object_arg(1, 2, 3))
    print(use_combined_inferred_result(Pair(1, 2)), use_combined_managed(Managed("owned", 7)))
    print(use_combined_default(Pair(1, 2)), use_combined_keyword(Pair(1, 2)))
    print(use_combined_rebind(), events)
    print(use_combined_local(1, 2, 3))
    print(use_combined_snapshot())
    globals()["transform"] = original_transform
    print(use_combined_snapshot())
    globals()["transform"] = bad_tuple_transform
    try:
        use_combined_local(1, 2, 3)
    except TypeError:
        print("tuple rejected")
    globals()["transform"] = bad_class_transform
    try:
        use_combined_local(1, 2, 3)
    except TypeError:
        print("wrong class rejected")
    globals()["transform"] = original_transform
    try:
        use_combined_local(1, 2, -1)
    except ValueError as exc:
        print("caught", exc)
    del globals()["transform"]
    try:
        use_combined_rebind()
    except NameError:
        print("unbound", events)


main()
"""

COMBINED_EXPECTED = (
    "402\n402\n4 4\n3 7\n3 3\n804 [5]\n3122\n8627\n1407\n"
    "tuple rejected\nwrong class rejected\ncaught negative transform\nunbound [5]\n"
)


def _write_valueclass_combined_import(tmp_path):
    (tmp_path / "sicall_value_prov.py").write_text(COMBINED_PROVIDER)
    main = tmp_path / "sicall_value_combined_main.py"
    main.write_text(COMBINED_MAIN)
    return main


def test_live_import_pointer_free_valueclass_combined_abi(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    main = _write_valueclass_combined_import(tmp_path)
    paths = [str(tmp_path / "sicall_value_prov.py"), str(main)]
    names = ["sicall_value_prov", "sicall_value_combined_main"]
    modules, exports, derived = build_closed_world_context(paths, names)
    assert exports[names[0]]["transform"]["needs_object"]
    module = next(module for module in modules if module.name == names[1])
    external = {name: value for name, value in exports.items() if name != module.name}
    typed = infer_module(module, external_exports=external, derived_class_map=derived)
    codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
    codegen._native_module_exports = exports
    codegen._sibling_module_inits = tuple(external)
    text = str(codegen.generate(typed))
    for name in ("use_combined_formal", "use_combined_local",
                 "use_combined_rebind", "use_combined_snapshot"):
        body = _function_body(text, name)
        guard = body.index("@py_func_slot_has_native_entry(")
        assert re.search(r"call \{ i64, i64 \}[^\n]*@user_sicall_value_prov_transform\(\{ i64, i64 \}", body), name
        assert body.index("transform.import.payload.arg.value") < guard
        fallback = body.index("transform.import.payload.arg.box", guard)
        assert guard < fallback < body.index("@py_valuebox_new(", fallback)
        assert "@py_obj_call_slots(" in body and "@py_obj_isinstance(" in body
        assert "transform.import.payload.dynamic" in body
        assert "transform.import.payload.done" in body
    for name in ("use_combined_inferred_arg", "use_combined_object_arg",
                 "use_combined_inferred_result", "use_combined_object_result",
                 "use_combined_boxed_return", "use_combined_managed",
                 "use_combined_default", "use_combined_keyword"):
        body = _function_body(text, name)
        assert ".import.payload.arg" not in body, name
        assert ".import.payload.dynamic" not in body, name
    assert "strict.nolib.stub" not in text


@pytest.mark.integration
def test_live_import_pointer_free_valueclass_combined_native(tmp_path, pcc_runtime_archive):
    main = _write_valueclass_combined_import(tmp_path)
    output = tmp_path / "sicall_value_combined_main"
    compile_python(str(main), str(output), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/usr/bin/false",
                       PCC_HOST_PCC="/usr/bin/false")
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(output)], env=environment, capture_output=True,
                            text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, COMBINED_EXPECTED, "")
