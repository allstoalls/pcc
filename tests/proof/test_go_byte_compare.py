"""Exact source projection and conditional dual-owner read/bounds proof."""
import pytest
from pcc.proof import extract_go_byte_compare as extract
from pcc.proof.session import Session


def test_go_byte_compare_source_projection_current():
    assert extract.OUTPUT.read_text()==extract.translate()


def test_go_byte_compare_conditional_kernel():
    Session().check_file(str(extract.OUTPUT.with_name("go_byte_compare.py")))


@pytest.mark.parametrize("name,old,new",[
    ("emitter",'b.icmp_unsigned("<", index, extent)','b.icmp_unsigned("<=", index, extent)'),
    ("emitter",'b.icmp_unsigned("<", x, y)','b.icmp_signed("<", x, y)'),
    ("emitter",'a, z = b.call(data, [left]), b.call(data, [right])','a, z = b.call(data, [left]), b.call(data, [left])'),
    ("lowerer",'for slot, length in reversed(tuple(self.owners.values())):','for slot, length in tuple(self.owners.values())[:1]:'),
    ("lowerer",'b.position_at_end(failed)\n        self.retire()','b.position_at_end(failed)\n        pass'),
    ("lowerer",'result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)\n            self.retire()','self.retire()\n            result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)'),
    ("runtime",'return load_i64(_metadata(load_ptr(handle, H_OBJECT)), M_COUNT)','return 0'),
])
def test_wrong_byte_compare_projection_refused(tmp_path,name,old,new):
    source=getattr(extract,name.upper()); text=source.read_text();assert old in text
    mutant=tmp_path/source.name;mutant.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):
        extract.translate(**{name:mutant})
