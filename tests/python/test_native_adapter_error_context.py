"""A generated adapter owns its exception edges and extracted arguments."""

import os
import re
import subprocess
import sys

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.python.pipeline import compile_python


PROGRAM = '''from pcc import valueclass, i64
@valueclass
class Pair:
    first: i64
    second: i64
class Carrier:
    def consume(self, value: Pair) -> i64:
        return value.first
def run():
    carrier = Carrier()
    function = carrier.consume
    assert function(Pair(i64(7), i64(8))) == 7
    try:
        function(object())
    except TypeError:
        pass
    else:
        raise AssertionError("bad adapter argument accepted")
    print("ADAPTER_SCOPE_OK")
run()
'''


@pytest.mark.parametrize("direct", [False, True], ids=["text", "indexed"])
def test_adapter_error_edges_stay_in_the_adapter(tmp_path, monkeypatch, direct):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1" if direct else "0")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source = tmp_path / "adapter_scope.py"
    source.write_text(PROGRAM)
    output = tmp_path / "adapter_scope.ll"
    compile_python(str(source), str(output), emit_llvm_only=True,
                   backend="self", ir_scaffold_mode="on",
                   target_triple="arm64-apple-darwin")
    text = output.read_text()
    assert "native.adapter.input.unwind" in text
    assert emit_owned_object(text, "arm64-apple-darwin")[:4] == b"\xcf\xfa\xed\xfe"


@pytest.mark.integration
def test_native_adapter_propagates_argument_type_error(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    source = tmp_path / "adapter_scope.py"
    source.write_text(PROGRAM)
    output = tmp_path / "adapter_scope"
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        run = subprocess.run([str(output)], capture_output=True, text=True, timeout=30,
                             env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert run.returncode == 0, (backend, run.stdout, run.stderr)
        assert run.stdout == "ADAPTER_SCOPE_OK\n"


RAISING = '''class Account:
    def __init__(self) -> None:
        self.stored = 0
        self.calls = []

    @property
    def balance(self) -> int:
        return self.stored

    @balance.setter
    def balance(self, value: int) -> None:
        if value < 0:
            raise ValueError("negative balance")
        self.stored = value

    @property
    def open(self) -> bool:
        raise LookupError("no state")

    def note(self, value) -> None:
        self.calls.append(value)
        if value == 2:
            raise KeyError(value)

    def scale(self, value) -> float:
        raise ZeroDivisionError("scale")


def store(account, value):
    try:
        account.balance = value
        print("stored", account.balance)
    except ValueError as error:
        print("refused", error, account.stored)


def main():
    account = Account()
    account.balance = 30
    try:
        account.balance = -1
        print("stored")
    except ValueError as error:
        print("refused", error)
    store(account, 7)
    store(account, -7)
    try:
        setattr(account, "balance", -9)
        print("stored")
    except ValueError as error:
        print("refused", error)
    try:
        print(getattr(account, "open"))
    except LookupError as error:
        print("lookup", error)
    try:
        results = list(map(account.note, [1, 2, 3]))
        print("mapped", results)
    except KeyError as error:
        print("stopped", error, account.calls)
    try:
        print(sorted([1], key=account.scale))
    except ZeroDivisionError as error:
        print("key", error)
    print(account.balance)


main()
'''


def test_an_adapter_returns_null_for_a_callee_that_raised(tmp_path, monkeypatch):
    """A ``-> None`` or scalar callee cannot say that it raised."""
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    source, output = tmp_path / "raising.py", tmp_path / "raising.ll"
    source.write_text(RAISING)
    compile_python(str(source), str(output), emit_llvm_only=True, backend="self",
                   ir_scaffold_mode="on", target_triple="arm64-apple-darwin")
    text = output.read_text()
    checked = 0
    for name, body in re.findall(r"^define ptr @(\w+_native_adapter(?:_vector)?)\([^\n]*\{\n(.*?)^\}", text, re.M | re.S):
        if not re.search(r"_(?:balance_property_setter|open_property|note_method|scale_method)_native", name):
            continue
        callee = re.search(r"call (?:void|i1|double) \([^\n]*@user_", body)
        assert callee, (name, body)
        raised = body.index("@py_err_occurred()", callee.end())
        assert raised < body.index("ret ptr null") < body.rindex("ret ptr %"), (name, body)
        checked += 1
    assert checked == 8


@pytest.mark.integration
def test_a_raise_behind_an_adapter_is_caught_where_it_happens(tmp_path, pcc_runtime_archive):
    source, program = tmp_path / "raising.py", tmp_path / "raising"
    source.write_text(RAISING)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, check=True)
    compile_python(str(source), str(program), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(program)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert run.stdout == expected.stdout
