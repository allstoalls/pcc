"""Exact source-bound Equal value/owner proof and deliberate mutations."""
import pytest
from pcc.proof import extract_go_byte_equal as extract
from pcc.proof.session import Session


def test_go_byte_equal_source_projection_current():
    assert extract.OUTPUT.read_text() == extract.translate()


def test_go_byte_equal_kernel():
    Session().check_file(str(extract.OUTPUT.with_name("go_byte_equal.py")))


@pytest.mark.parametrize("source,old,new", [
    ("fusion",'icmp_signed("==", result, ir.Constant(ir.IntType(64), 0))',
        'icmp_signed("!=", result, ir.Constant(ir.IntType(64), 0))'),
    ("fusion",'lowerer.builder.call(compare, list(lowerer.function.args))',
        'lowerer.builder.call(compare, [lowerer.function.args[0], lowerer.function.args[0]])'),
    ("fusion",'operand.symbol is not analyzer.function.parameters[index]',
        'operand.symbol is not analyzer.function.parameters[0]'),
    ("lowerer",'result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)\n            self.retire()',
        'self.retire()\n            result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)'),
])
def test_equal_source_mutants_refused(tmp_path,source,old,new):
    path=getattr(extract,source.upper())
    text=path.read_text();assert old in text
    replacement=tmp_path/path.name;replacement.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(**{source:replacement})
