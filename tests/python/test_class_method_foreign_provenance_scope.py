"""A method owns its local object-domain metadata and restores its caller."""
from __future__ import annotations

import re
import subprocess

import pytest

from pcc.frontends.python.codegen.class_gen import ClassLowering
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.owned_ir_validation import verify_ir_text


def _codegen(source):
    module = infer_module(parse_and_lift(source, "method_domains.py", "method_domains"))
    return module, L1CodeGen(module, ir_scaffold_mode="on")


def _body(text, method):
    match = re.search(
        r"(?ms)^define[^\n]*@user_method_domains_Probe_" + method
        + r"\([^\n]*\).*?^}", text,
    )
    assert match is not None
    return match.group(0)


def _assert_reads_module_global(body, name):
    """The import statement is what fails when its module is missing, so a
    use of the name is an ordinary native read of the module's global."""
    assert "strict.nolib.stub" not in body
    assert re.search(r"@py_module_attr_get_site_indexed\(ptr @\.pcc\.module\.attr\.site\.method_domains\." + name + r"\b", body)
    assert "@py_cpy_" not in body


@pytest.mark.parametrize("decorator", ("", "    @staticmethod\n", "    @classmethod\n"))
def test_prior_method_foreign_local_does_not_taint_native_parameter(decorator):
    prefix = "" if "staticmethod" in decorator else ("cls, " if "classmethod" in decorator else "self, ")
    module, codegen = _codegen(
        "from decimal import Decimal\n"
        "def consume(*, value, **extras):\n    return value\n"
        "class Probe:\n"
        "    def read_foreign(self):\n"
        "        signature = Decimal('1')\n"
        "        return signature\n"
        + decorator
        + "    def write_native(" + prefix + "signature):\n"
        "        return consume(value=signature)\n"
    )
    text = str(codegen.generate(module))
    native = _body(text, "write_native")
    foreign = _body(text, "read_foreign")
    _assert_reads_module_global(foreign, "Decimal")
    assert "strict.nolib.stub" not in native
    assert not re.search(r"\bcall [^\n]*@py_cpy_", text)
    # The call borrows the parameter's own frame slot.
    assert re.search(r"store ptr %signature\.addr\.[\d.]+, ptr %", native)
    assert "@py_obj_call_keywords_borrowed_roots(" in native
    verify_ir_text(text)


def test_method_foreign_capture_is_native():
    module, codegen = _codegen(
        "from decimal import Decimal\n"
        "class Probe:\n"
        "    def capture_foreign(self):\n"
        "        existing = Decimal('1')\n"
        "        return lambda value: existing\n"
    )
    text = str(codegen.generate(module))
    _assert_reads_module_global(_body(text, "capture_foreign"), "Decimal")
    assert not re.search(r"\bcall [^\n]*@py_cpy_", text)
    verify_ir_text(text)


@pytest.mark.parametrize("fail", (False, True))
def test_method_restores_enclosing_foreign_metadata(monkeypatch, fail):
    module, codegen = _codegen("class Probe:\n    def target(self):\n        return 1\n")
    outer_flags = {"outer": True}
    outer_values = {object()}
    outer_owned = {object()}
    # Observe at actual method entry so module-generation setup cannot erase
    # the enclosing state supplied to the scope under test.
    original = ClassLowering._emit_method_body
    observed = []
    class StopMethod(Exception):
        pass
    def emit_method(self, *args):
        self.parent._cpy_env_flags = outer_flags
        self.parent._cpy_values = outer_values
        self.parent._owned_cpy_values = outer_owned
        try:
            return original(self, *args)
        finally:
            assert self.parent._cpy_env_flags is outer_flags
            assert self.parent._cpy_values is outer_values
            assert self.parent._owned_cpy_values is outer_owned
            observed.append(True)
    original_stmts = L1CodeGen._emit_stmts
    def emit_stmts(self, stmts):
        if getattr(self.current_func_def, "name", None) == "target":
            assert not self._cpy_env_flags
            assert not self._cpy_values
            assert not self._owned_cpy_values
            if fail:
                raise StopMethod()
        return original_stmts(self, stmts)
    monkeypatch.setattr(ClassLowering, "_emit_method_body", emit_method)
    monkeypatch.setattr(L1CodeGen, "_emit_stmts", emit_stmts)
    if fail:
        with pytest.raises(StopMethod):
            codegen.generate(module)
    else:
        codegen.generate(module)
    assert observed
    assert outer_flags == {"outer": True}


def test_generator_method_does_not_inherit_prior_foreign_local():
    module, codegen = _codegen(
        "from decimal import Decimal\n"
        "def consume(*, value, **extras):\n    return value\n"
        "class Probe:\n"
        "    def read_foreign(self):\n"
        "        signature = Decimal('1')\n"
        "        return signature\n"
        "    def iter_native(self, signature):\n"
        "        yield consume(value=signature)\n"
    )
    text = str(codegen.generate(module))
    assert "iter_native" in text
    verify_ir_text(text)


def test_method_reads_a_foreign_module_global():
    module, codegen = _codegen(
        "from decimal import Decimal as foreign_global\n"
        "class Probe:\n"
        "    def read_foreign_global(self):\n"
        "        return foreign_global('1')\n"
    )
    text = str(codegen.generate(module))
    _assert_reads_module_global(_body(text, "read_foreign_global"), "foreign_global")
    assert not re.search(r"\bcall [^\n]*@py_cpy_", text)
    verify_ir_text(text)


def test_a_missing_module_fails_at_its_import(tmp_path, pcc_runtime_archive):
    source = tmp_path / "missing.py"
    source.write_text(
        "print('before')\n"
        "from pcc_no_such_module import Thing\n"
        "class Probe:\n    def use(self):\n        return Thing(1)\n"
        "Probe().use()\n",
        encoding="utf-8",
    )
    binary = tmp_path / "missing"
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout) == (1, "before\n")
    assert result.stderr.rstrip().endswith("ModuleNotFoundError: No module named 'pcc_no_such_module'")
