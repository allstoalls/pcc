"""The exact Java terminal-throw projection and deliberately incorrect routes."""
from pathlib import Path

import pytest

from pcc.proof import extract_java_throw as extract
from pcc.proof.session import CheckError, Session


def test_current_java_throw_projection_and_kernel():
    assert extract.OUTPUT.read_text() == extract.translate()
    Session().check_file(str(extract.OUTPUT.with_name('java_throw.py')))


@pytest.mark.parametrize('old,new', [
    ('return self.acquire_pending(value if owned else self.runtime.clone(self.builder, value))',
     'return self.acquire_pending(self.runtime.clone(self.builder, value) if owned else value)'),
    ('b.call(site, [ir.Constant(I32, 0)])', 'b.call(site, [ir.Constant(I32, 1)])'),
    ('b.call(site, [ir.Constant(I32, -1)])', 'b.call(site, [ir.Constant(I32, 0)])'),
    ('b.call(body, list(function.args), tail=False)', 'b.call(body, list(function.args), tail=True)'),
    ('frame_pointer = b.call(frame, [ir.Constant(I32, 0)])',
     'frame_pointer = b.call(frame, [ir.Constant(I32, 1)])'),
    ('b.call(unwind, [value, frame_pointer])', 'b.call(unwind, [NULL, frame_pointer])'),
    ('b.call(self.library(TRAPS, "uncaught", "(Ljava/lang/Throwable;)V"), [value])',
     'b.call(self.library(TRAPS, "uncaught", "(Ljava/lang/Throwable;)V"), [NULL])'),
    ('b.call(self.library(TRAPS, "uncaught", "(Ljava/lang/Throwable;)V"), [value])\n        b.unreachable()',
     'b.call(self.library(TRAPS, "uncaught", "(Ljava/lang/Throwable;)V"), [value])\n        b.ret_void()'),
])
def test_wrong_throw_route_has_no_proof(tmp_path, old, new):
    text = extract.LOWERING.read_text()
    assert text.count(old) == 1
    mutant = tmp_path / 'source_object_lowering.py'
    mutant.write_text(text.replace(old, new))
    projected = extract.translate(mutant)
    assert projected != extract.translate()
    session = Session()
    session._check_source('<mutant>', 'pcc.proof.java_throw_source', projected)
    with pytest.raises(CheckError) as rejected:
        session.load('pcc.proof.java_throw')
    assert Path(rejected.value.path).name == 'java_throw.py'


@pytest.mark.parametrize('old,new', [
    ('self.throw_handle(self.own(node.children[0]))', 'self.throw_handle(self.value(node.children[0])[0])'),
    ('symbol = method_body_symbol(*key) if foreign_entry else method_symbol(*key)',
     'symbol = method_symbol(*key)'),
    ('self.export_boundary(key, signature, function)', 'pass'),
    ('function.linkage = "internal"\n            self.functions[key] = function',
     'function.linkage = "external"\n            self.functions[key] = function'),
    ('b.call(unwind, [value, frame_pointer])',
     'self.runtime.drop(b, value)\n        b.call(unwind, [value, frame_pointer])'),
    ('self.language_call(self.library(TRAPS, "nullReference", "()V"), [])',
     'b.call(self.library(TRAPS, "nullReference", "()V"), [])'),
])
def test_unknown_or_unowned_routes_are_refused(tmp_path, old, new):
    text = extract.LOWERING.read_text()
    assert text.count(old) == 1
    mutant = tmp_path / 'source_object_lowering.py'
    mutant.write_text(text.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(mutant)


def test_only_the_reporting_class_of_the_library_counts(monkeypatch):
    current = extract.translate()
    genuine = Path.read_text
    source = genuine(extract.LIBRARY)

    def projected(old, new):
        assert source.count(old) == 1
        monkeypatch.setattr(Path, 'read_text', lambda path, *args, **kwargs: source.replace(old, new)
                            if path == extract.LIBRARY else genuine(path, *args, **kwargs))
        return extract.translate()

    assert projected('public int indexOf(String text) { return indexOf(text, 0); }',
                     'public int indexOf(String text) { return -1; }') == current
    assert projected('if (error == null) { error = new NullPointerException(); }', '') != current


def test_mismatched_neutral_pass_decoder_is_refused(tmp_path):
    text = extract.UNWIND.read_text()
    old = 'if (code[2] == 0x90) return 1;'
    assert text.count(old) == 1
    mutant = tmp_path / 'unwinding.py'
    mutant.write_text(text.replace(old, 'if (code[2] == 0x90) return 2;'))
    with pytest.raises(ValueError, match='pass-mark decoder'):
        extract.translate(unwind_path=mutant)
