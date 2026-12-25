"""Actual Count source projection, kernel, and deliberate semantic mutants."""
import pytest
from pcc.proof import extract_go_byte_count as extract
from pcc.proof.session import Session


def test_go_byte_count_source_projection_current():
    assert extract.OUTPUT.read_text() == extract.translate()


def test_go_byte_count_kernel():
    Session().check_file(str(extract.OUTPUT.with_name("go_byte_count.py")))


@pytest.mark.parametrize("source,old,new",[
    ("emitter",'b.icmp_unsigned("<", index, length)','b.icmp_unsigned("<=", index, length)'),
    ("emitter",'b.icmp_unsigned("==", value, needle)','b.icmp_unsigned("!=", value, needle)'),
    ("emitter",'counted = b.add(total, increment)','counted = b.add(total, one)'),
    ("emitter",'b.ret(b.call(fallback, [handle, needle]))','b.ret(ir.Constant(i64, 0))'),
    ("ordinary",'payload = b.call(data, [owner])','payload = b.call(data, [limit])'),
    ("ordinary",'self.builder.cbranch(compare("<", index, limit), body, done)',
                'self.builder.cbranch(compare("<=", index, limit), body, done)'),
    ("lowerer",'result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)\n            self.retire()',
               'self.retire()\n            result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)'),
])
def test_count_source_mutants_refused(tmp_path, source, old, new):
    path = getattr(extract, source.upper())
    text = path.read_text()
    assert old in text
    replacement = tmp_path / path.name
    replacement.write_text(text.replace(old, new, 1))
    with pytest.raises(ValueError):
        extract.translate(**{source: replacement})
