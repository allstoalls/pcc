"""File NEW results publish before parking or argument disposal."""
from __future__ import annotations

import re
import textwrap

import pytest

from tests.python.test_shared_call_binding import _emit, _function
from tests.python.test_slot_call_subscript_producers import _assert_immediate_publication
from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)


@pytest.mark.parametrize("method,runtime", (
    ("read()", "py_file_read_all"),
    ("read(3)", "py_file_read"),
    ("readline()", "py_file_readline"),
    ("readline(3)", "py_file_readline"),
))
@pytest.mark.parametrize("site", ("return", "argument", "default", "later-error"))
def test_file_read_publishes_before_error_checks(method, runtime, site):
    expression = "stream." + method
    body = {
        "return": "return " + expression,
        "argument": "return take(value=" + expression + ")",
        "default": "def selected(value=" + expression + "):\n            return value\n        return selected()",
        "later-error": "return take(value=" + expression + ", later=fail())",
    }[site]
    text = _emit(
        "def take(*, value, later=None, **extras):\n    return value\n"
        "def fail():\n    raise ValueError('later')\n"
        "def probe(path: str):\n    with open(path) as stream:\n        " + body + "\n"
    )
    _assert_immediate_publication(text, runtime)
    assert "@py_cpy_" not in _function(text)


def test_file_receiver_is_copied_before_limit_callback_and_reloaded_for_read():
    body = _function(_emit(
        "def limit():\n    return 3\n"
        "def probe(path: str):\n    with open(path) as stream:\n        return stream.read(limit())\n"
    ))
    call = body.index("@user_binding_limit(")
    read = body.index("@py_file_read(")
    # One collector: the receiver is copied into its own root, no lease.
    assert re.search(r"@pcc_gc_root_copy(?:_local)?\(", body[:call])
    assert "@pcc_gc_root_copy_lease(" not in body
    assert call < body.index("@py_index_i64_checked(") < read
    _assert_immediate_publication(body, "py_file_read")


PROGRAM = textwrap.dedent('''\
    import gc
    import re
    events = []
    def part(label, value):
        events.append(label)
        gc.collect()
        return value
    def take(*, value, later=None, **extras):
        gc.collect()
        return value
    def fail():
        gc.collect()
        raise ValueError('later')
    def main():
        with open('file-re-input.txt', 'w', newline='\\n') as stream:
            assert stream.write('alpha beta\\ngamma\\n') == 17
            assert stream.tell() == 17
            assert stream.flush() is None
        with open('file-re-input.txt') as stream:
            assert take(value=stream.read(5)) == 'alpha'
            assert stream.seek(0) == 0
            assert take(value=stream.readline()) == 'alpha beta\\n'
            def saved(value=stream.read()):
                gc.collect()
                return value
            assert saved() == 'gamma\\n'
            assert saved() is saved()
        try:
            stream.read()
        except ValueError:
            pass
        else:
            raise AssertionError('closed file accepted')
        compiled = take(value=re.compile(flags=part('flags', 0), pattern=part('pattern', '[a-z]+')))
        assert compiled.pattern == '[a-z]+'
        assert events == ['flags', 'pattern']
        events.clear()
        assert take(value=re.findall(part('pattern', '[a-z]+'), part('text', 'alpha beta'), part('flags', 0))) == ['alpha', 'beta']
        assert events == ['pattern', 'text', 'flags']
        def saved_pattern(value=re.compile('[a-z]+')):
            gc.collect()
            return value
        assert saved_pattern() is saved_pattern()
        try:
            take(value=re.findall('[a-z]+', 'alpha beta'), later=fail())
        except ValueError as error:
            assert str(error) == 'later'
        else:
            raise AssertionError('later exception lost')
        print('FILE_RE_RESULT_OWNERS_OK')
    main()
''')


def test_file_re_program_reference(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert_reference_program(PROGRAM, "FILE_RE_RESULT_OWNERS_OK\n", tmp_path)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_file_re_result_native_five_gc(python_program_compiler, request,
                                      explicit_owned_runtime, tmp_path, capfd, monkeypatch):
    monkeypatch.chdir(tmp_path)
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, "FILE_RE_RESULT_OWNERS_OK\n", tmp_path,
                         python_program_compiler, mode, explicit_owned_runtime, capfd)


@pytest.mark.parametrize("name,parameters,defaults", (
    ("_call_releasing_operands", ("self", "runtime_name", "args", "operands", "span", "name"), (False, False, False, False, False, True)),
))
def test_regex_helper_native_exports_and_callers(name, parameters, defaults):
    from inspect import Parameter, signature
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_METHODS
    from pcc.frontends.python.codegen._l1_codegen_static_methods import L1_CODEGEN_STATIC_METHODS
    from pcc.frontends.python.codegen.layer1_support import _default_native_module_exports
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    static = {entry["name"]: entry for entry in L1_CODEGEN_STATIC_METHODS}
    exports = _default_native_module_exports("pcc.frontends.python.codegen.layer1")
    native = {entry["name"]: entry for entry in exports["pcc.frontends.python.codegen.layer1"]["L1CodeGen"]["methods"]}
    assert name in L1_CODEGEN_HOST_METHODS and static[name] == native[name]
    assert tuple(item["name"] for item in static[name]["call_sig"]) == parameters
    assert tuple(item["has_default"] for item in static[name]["call_sig"]) == defaults
    actual = signature(getattr(L1CodeGen, name)).parameters
    assert tuple(actual) == parameters
    assert tuple(item.default is not Parameter.empty for item in actual.values()) == defaults
    args = ", ".join(parameters[1:])
    source = ("from pcc.frontends.python.codegen.layer1 import L1CodeGen\n"
              + "def probe(codegen: L1CodeGen, " + args + "):\n"
              + "    return codegen." + name + "(" + args + ")\n")
    module = infer_module(parse_and_lift(source, "binding.py", "binding"), external_exports=exports)
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    codegen._prefer_native_callable_values = True
    codegen._native_module_exports = exports
    body = _function(str(codegen.generate(module)))
    assert_external_annotation_method_call(body, name, len(parameters))
    assert "@py_cpy_" not in body


def assert_external_annotation_method_call(body, name, arity):
    """A call of L1CodeGen.NAME through a `codegen: L1CodeGen` annotation.

    An annotation is no proof of the runtime receiver (a91caaafa): a boxed
    result binds NAME live (getattr, then a pcc call), never through
    py_cpy_. A direct call of the method body keeps the static arity.
    """
    symbol = "user_pcc_frontends_python_codegen_layer1_L1CodeGen_" + name
    call = re.search(r"call [^\n]*@" + symbol + r"\(([^\n]*)\)", body)
    if call is not None:
        assert len(call.group(1).split(",")) == arity
        return
    assert re.search(r"@py_obj_(?:load_method|getattr)\([^\n]*@\.pyattr\." + re.escape(name) + r"\b", body), name
    assert re.search(r"@py_obj_call", body), name
