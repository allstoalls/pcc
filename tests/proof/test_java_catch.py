"""Source extraction and checked protocol mutation controls; never execute a mutant."""
from pathlib import Path

import pytest

from pcc.proof import extract_java_catch as extract
from pcc.proof.session import CheckError, Session


def test_current_java_catch_source_and_kernel():
    assert extract.OUTPUT.read_text() == extract.translate()
    Session().check_file(str(extract.OUTPUT.with_name('java_catch.py')))


@pytest.mark.parametrize('old,new', [
    ('for slot in reversed(slots):', 'for slot in slots:'),
    ('b.store(NULL, slot)\n            self.lowerer.runtime.drop(b, value)',
     'self.lowerer.runtime.drop(b, value)\n            b.store(NULL, slot)'),
    ('b.store(value, slot)\n        b.store(NULL, self.exception)',
     'b.store(NULL, self.exception)\n        b.store(value, slot)'),
    ('b.store(value, self.exception)\n        self.move(value, required=True)',
     'self.move(value, required=True)\n        b.store(value, self.exception)'),
    ('b.store(owner, self.exception)\n        b.branch(self.cleanup())',
     'b.branch(self.cleanup())\n        b.store(owner, self.exception)'),
    ('b.store(NULL, self.exception)\n        lowerer.resume_throw(value)',
     'lowerer.resume_throw(value)\n        b.store(NULL, self.exception)'),
])
def test_reordered_owner_protocol_has_no_proof(tmp_path, old, new):
    text = extract.FRAME.read_text()
    assert text.count(old) == 1
    mutant = tmp_path / 'source_exception_lowering.py'
    mutant.write_text(text.replace(old, new))
    projected = extract.translate(frame_path=mutant)
    assert projected != extract.translate()
    session = Session()
    session._check_source('<mutant>', 'pcc.proof.java_catch_source', projected)
    with pytest.raises(CheckError) as rejected:
        session.load('pcc.proof.java_catch')
    assert Path(rejected.value.path).name == 'java_catch.py'


@pytest.mark.parametrize('owner,old,new', [
    ('frame', 'self.pending[value] = slot', 'self.pending[value] = self.exception'),
    ('frame', 'slot = self.lowerer.entry_slot(POINTER, NULL)', 'slot = self.lowerer.entry_slot(POINTER)'),
    ('frame', 'self.move(value, required=True)', 'self.move(value)'),
    ('lowerer', 'self.builder.cbranch(conforms, selected, next_clause)', 'self.builder.cbranch(conforms, next_clause, selected)'),
    ('lowerer', 'handle = self.acquire_pending(self.runtime.allocate(self.builder, self.runtime.descriptor(ClassType(program.name)), word(1)))\n        self.construct',
     'handle = self.runtime.allocate(self.builder, self.runtime.descriptor(ClassType(program.name)), word(1))\n        self.construct'),
    ('lowerer', 'self.move_pending(value, required=True)\n            self.runtime.drop(self.builder, value)', 'self.runtime.drop(self.builder, value)'),
    ('frame', 'if unknown or reached & unsafe:', 'if False:'),
])
def test_unreviewed_or_missing_ownership_routes_refused(tmp_path, owner, old, new):
    path = extract.FRAME if owner == 'frame' else extract.LOWERING
    text = path.read_text()
    assert text.count(old) >= 1
    mutant = tmp_path / path.name
    mutant.write_text(text.replace(old, new, 1))
    with pytest.raises(ValueError):
        if owner == 'frame':
            extract.translate(frame_path=mutant)
        else:
            extract.translate(lowering_path=mutant)


@pytest.mark.parametrize('file,key,old,new', [
    ('source_annotation_metadata.py', 'annotation_owner',
     'registry.require_target(use, "CONSTRUCTOR" if method.is_constructor else "METHOD")',
     'registry.require_target(use, "METHOD")'),
    ('source_annotation_metadata.py', 'annotation_owner',
     'method.annotations = registry.bind_many(method.annotation_uses, scope)',
     'method.annotations = ()'),
    ('source_syntax.py', 'base_parser',
     'children.append(self.statement(in_block=True))',
     'children.append(self.statement(in_block=False))'),
    ('source_sema.py', 'base_sema',
     'assigned = self.statements(node.children, assigned)',
     'assigned = self.statements(node.children, set())'),
    ('source_blank_final.py', 'blank_final',
     'point = self.point(incoming, kill=bit, da_generate=bit)',
     'point = self.point(incoming, da_generate=bit)'),
    ('source_object_types.py', 'object_types',
     'mapping = dict(zip(variables, explicit_types))', 'mapping = {}'),
    ('source_object_project.py', 'object_project',
     'owner = program.name + "#method:" + str(ordinal) + ":" + method.token.text', 'owner = program.name'),
    ('source_types.py', 'types',
     'return "Ljava/lang/Object;"', 'return "Ljava/lang/String;"'),
    ('source_object_types.py', 'object_types',
     'binding, = target.arguments', 'binding = lower if lower is not None else OBJECT'),
    ('source_object_types.py', 'object_types',
     'return self.solve_implicit(pending.node.symbol, target, pending.node.token) is not None', 'return True'),
    ('source_object_sema.py', 'sema',
     'self.complete_implicit_call(node, target)', 'self.complete_implicit_call(node, OBJECT)'),
    ('source_object_project.py', 'object_project',
     'self.check_generic_varargs_declaration(method)', 'pass'),
    ('source_object_types.py', 'object_types',
     'fixed = len(actual) == 1 and (actual[0] == "null" or isinstance(actual[0], ObjectArrayType))',
     'fixed = False'),
    ('source_object_types.py', 'object_types',
     'if lower is not None and lower != concrete:', 'if False:'),
    ('source_object_types.py', 'object_types',
     'if plan.method.is_varargs and not self.reifiable_scalar(binding):', 'if False:'),
    ('source_object_types.py', 'object_types',
     'variable_arity=plan.variable_arity,', 'variable_arity=False,'),
])
def test_inherited_catch_flow_dependencies_are_locked(monkeypatch, file, key, old, new):
    # Change only an inherited source read. No changed program is compiled.
    target = extract.ROOT / 'frontends/java' / file
    genuine = Path.read_text
    source = genuine(target)
    assert source.count(old) == 1
    def read(path, *args, **kwargs):
        return source.replace(old, new) if path == target else genuine(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', read)
    with pytest.raises(ValueError, match='unreviewed Java catch source inventory: ' + key):
        extract.translate()


@pytest.mark.parametrize('file,old,new,refused', [
    # A native method that keeps, drops or makes a handle, or calls Java code.
    ('frontends/java/source_object_runtime.py', 'b.ret(self.clone(b, self.string(b, record)))',
     'self.clone(b, self.string(b, record))\n            b.ret(NULL)', 'keeps a handle'),
    ('frontends/java/source_object_runtime.py', 'text, part, start = arguments\n',
     'text, part, start = arguments\n            self.drop(b, text)\n', 'reaches self.drop'),
    ('frontends/java/source_object_runtime.py', 'text, part, start = arguments\n',
     'text, part, start = arguments\n            self.lowerer.language_call(function, [], b)\n', 'reaches self.lowerer'),
    ('ir/managed.py', 'stdlib_bindings.call(self.module, builder, "pcc_buffer_move", [target, size, source, size])',
     'self.drop(builder, target)', 'reaches self.drop'),
    ('ir/stdlib_bindings.py', 'if spec.blocks or spec.allocates:', 'if spec.blocks:', 'may allocate'),
    # Everything else of these two modules is still pinned.
    ('ir/managed.py', 'def drop(self, builder, handle):\n', 'def drop(self, builder, handle):\n        return\n', 'managed_ir'),
    ('frontends/java/source_object_runtime.py', 'def conforms(self, builder, handle, target):\n',
     'def conforms(self, builder, handle, target):\n        handle = target\n', 'runtime'),
])
def test_native_methods_own_nothing(monkeypatch, file, old, new, refused):
    target = extract.ROOT / file
    genuine = Path.read_text
    source = genuine(target)
    assert source.count(old) == 1
    monkeypatch.setattr(Path, 'read_text', lambda path, *args, **kwargs: source.replace(old, new)
                        if path == target else genuine(path, *args, **kwargs))
    with pytest.raises(ValueError, match='(unreviewed Java catch source inventory|premise changed): .*' + refused):
        extract.translate()
