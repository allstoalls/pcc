"""Source projection and conditional transfer proof for a pointer-free byte owner."""
from pathlib import Path

import pytest

from pcc.proof import extract_go_byte_owner as extract
from pcc.proof.session import Session


def test_go_byte_owner_source_projection_current():
    assert extract.OUTPUT.read_text()==extract.translate()


def test_go_byte_owner_conditional_transfer_kernel():
    Session().check_file(str(extract.OUTPUT.with_name("go_byte_owner.py")))


@pytest.mark.parametrize("name,old,new",[
    ("emitter","GO_MAX_ALLOC = 1 << 48","GO_MAX_ALLOC = 1 << 63"),
    ("emitter",'runtime.allocate(b, "uint8", n, temporary)','runtime.allocate(b, "uintptr", n, temporary)'),
    ("emitter","b.store(n, length_out)","b.store(ir.Constant(i64, 0), length_out)"),
    ("emitter",'b.cbranch(b.icmp_unsigned("==", status, ir.Constant(i32, 0)), publish, failed)',
               'b.cbranch(b.icmp_unsigned("!=", status, ir.Constant(i32, 0)), publish, failed)'),
    ("lowerer","self.builder.call(self.drop, [self.builder.load(self.owner_slot)])","pass"),
    ("runtime","store_ptr(handle, H_OBJECT, obj)\n    store_i64(obj, PYTUPLEOBJECT_LEN_OFFSET",
               "store_ptr(output, 0, handle)\n    store_i64(obj, PYTUPLEOBJECT_LEN_OFFSET"),
    ("allocator","memset(obj, 0, size)","memset(obj, 1, size)"),
    ("lowerer",'if isinstance(expr.type, SliceType) and expr.kind not in ("library_array_bytes", "library_string_bytes"):\n                _gap(expr.token, "unproved scalar slice temporary")',
               'if False:\n                _gap(expr.token, "unproved scalar slice temporary")'),
    ("library","args=[value], type=BYTES, borrowed_slice=True)","args=[value], type=BYTES)"),
    ("library","        string = lower.expression(value)\n","        string = lower.expression(value)\n        lower.retire()\n"),
])
def test_wrong_byte_owner_projection_is_refused(tmp_path,name,old,new):
    source=getattr(extract,name.upper())
    text=source.read_text()
    assert old in text
    mutant=tmp_path/source.name
    mutant.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError,match="Go byte owner"):
        extract.translate(**{name:mutant})
