"""Execute class namespace copying with independently moving item owners.

These production-body models supplement, and do not replace, native GC
replays of prepared dict subclasses and type(name, bases, namespace).
"""
import ast
from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.test_dict_super_slot_roots import DictMemory
from tests.python.test_set_call_slot_roots import Block, Object
from tests.python.runtime_model_declarations import global_i32_declarations
from py_class_sources import joined_source_path


ROOT = Path(__file__).resolve().parents[2] / 'pcc/runtime/py'
PHASES = ('register', 'copy', 'acquire', 'callback', 'release', 'move', 'drop', 'unregister', 'lock')


class NamespaceMemory(DictMemory):
    def __init__(self, phase='none', **kwargs):
        super().__init__(phase, **kwargs)
        self.maps = {}
        self.frames = []
        self.writes = []
        self.mutate_source = False
        self.fail_write = False
        self.cleanup_error = False
        self.abc_inits = []
        self.named = []
        self.subclass_inits = []
        self.subclass_keywords = []
        self.ns.update({
            'c_ptr': object,
            'strlen': self.strlen,
            'pcc_gc_frame_enter': self.frame_enter,
            'pcc_gc_frame_leave': self.frame_leave,
            'pcc_gc_pin': self.pin,
            'pcc_gc_take_pinned_slot': self.take_pinned,
            'pcc_gc_take_slot': self.take_slot,
            'py_str_utf8': self.name,
            'py_list_get': self.list_get,
            'py_tuple_get': self.tuple_get,
            'py_dict_get': self.dict_get,
            '_class_own_member': self.own_member,
            '_class_fill_cell': self.fill_cell,
            '_class_new_implicit_method': lambda cls, name, of_class: 0,
            'py_class_write_namespace_key_slots': self.publish_key,
            'py_class_abort_definition_slots': self.abort_class,
            'py_class_new_runtime_layout': self.class_new,
            'py_frame_top': lambda: None,
            'py_class_init_abc': self.init_abc,
            'py_class_set_names': self.set_names,
            'py_class_init_subclass': self.init_subclass,
            # No base here has a metaclass that makes the class instead.
            '_bases_hooked_metaclass': lambda bases: None,
            # Nor does one come from a C extension.
            '_has_c_type_base': lambda bases: 0,
            '_names_native_base': lambda bases: 0,
            '_ptr_is_class': lambda value: isinstance(value, Object) and value.alive and value.tag == abi.PY_TYPE_CLASS,
            '_ptr_can_have_header': lambda value: isinstance(value, Object) and value.alive,
            # This model is the general slot protocol; the GC0 transaction
            # is test_dict_materialize_gc0_transaction's.
            '_dict_gc0_materialize': lambda receiver, kind, output: 0,
            # Dict materialization copies each owner without an address
            # lease and finishes the plan after the outermost unlock, as
            # test_dict_materialization_owners models it.
            'pcc_gc_root_copy_owned_prepare_locked': self.copy_owned_prepare,
            # The one collector's split copy (item 2 (d) U8): owning source only here.
            'pcc_gc_root_copy_prepare_locked': lambda destination, source, borrowed, plan: (
                self.copy_owned_prepare(destination, source, plan) if borrowed == 0
                else pytest.fail('unexpected borrowed namespace source')),
            'pcc_gc_store_root_plan_finish': self.copy_finish,
            'py_tuple_from_owned_roots': self.tuple_from_owned_roots,
            'py_list_append_from_slots': self.append_from_slots,
            # These classes have no builtin base, so no flag to mark.
            '_class_mark_builtin_roles': lambda cls: None,
            # None of them defines __eq__, which would clear __hash__.
            '_class_new_clear_hash': lambda cls: 0,
            # No namespace here binds __qualname__, which type.__new__ would
            # check and take out.
            '_class_check_declared_qualname': lambda namespace: 0,
            '_class_drop_plain_qualname': lambda cls: None,
            # Nor one of the methods that type.__new__ would wrap.
            '_class_new_implicit_method': lambda cls, name, of_class: 0,
        })
        for file, prefixes, names in (
            ('py_protocol_runtime.py', (), {'py_dict_storage_slots'}),
            ('freestanding_class_namespace.py', (), {'_class_namespace_source_locked', '_class_namespace_copy_locked', 'pcc_class_namespace_acquire_slots', 'pcc_class_namespace_install_slots'}),
            ('py_dict.py', ('_dict_materialize_',), {'py_dict_items', 'py_dict_get_default_slots',
                                                     '_dict_fast0_key_kind', '_dict_fast0_hash',
                                                     '_dict_get_default_gc0_locked',
                                                     '_dict_gc0_admitted_locked',
                                                     '_dict_table_lock', '_dict_table_unlock',
                                                     '_dict_graph_table_lock', '_dict_graph_table_unlock',
                                                     '_dict_read_lock', '_dict_read_unlock'}),
            ('py_class.py', ('_class_apply_',), {'_special_open', '_special_copy', '_special_adopt',
                '_special_drop', '_special_close', '_special_error', '_special_publish',
                'py_class_apply_namespace_dict', '_class_new_from_objects_body', '_class_new_default_module',
                '_class_declared_slots',
                '_class_new_from_objects', 'py_class_new_from_objects',
                '_class_write_acquire_namespace', '_class_read_namespace_body', 'py_class_read_namespace_slots'}),
        ):
            path = joined_source_path(ROOT / file)
            body = []
            module = ast.parse(path.read_text())
            self.maps.update(global_i32_declarations(module, self.ns))
            for node in module.body:
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id.startswith(('_CLASS_APPLY_', '_CLASS_OBJECTS_', '_DICT_MATERIALIZE_', '_CLASS_READ_', '_CLASS_WRITE_', '_KEY_')) for t in node.targets):
                    body.append(node)
                elif isinstance(node, ast.FunctionDef) and (node.name in names or node.name.startswith(prefixes)):
                    node.decorator_list = []
                    body.append(node)
            exec(compile(ast.Module(body, []), str(path), 'exec'), self.ns)

    def copy_owned_prepare(self, destination, source, plan):
        token = self.copy_prepare(destination, source, 0, plan)
        if token < 0:
            return token
        value = self.read(destination, 0)
        if isinstance(value, Object):
            value.leases -= token
        return 0

    def tuple_from_owned_roots(self, sources, count, output):
        pair = self.new_tuple(count)
        if pair is None:
            return -1
        self.write(output, 0, pair)
        for index in range(count):
            source = self.read(sources, index * abi.C_POINTER_SIZE)
            value = self.read(source, 0)
            if isinstance(value, Object):
                # An owned root holds no address lease (None is immortal).
                assert value.leases == (1000 if value is self.none else 0)
            pair.fields[abi.PYTUPLEOBJECT_ITEMS_OFFSET + index * abi.C_POINTER_SIZE] = value
            self.write(source, 0, None)
        # py_tuple_from_owned_roots: a status only, no output lease (4c).
        return 0

    def append_from_slots(self, destination, source, borrowed):
        assert borrowed == 0
        token = self.acquire(destination)
        self.collect('callback')
        self.lock()
        obj, value = self.read(destination, 0), self.read(source, 0)
        assert obj.alive and obj.leases > 0
        count = obj.fields[abi.PYLISTOBJECT_LENGTH_OFFSET]
        self.write(obj.fields[abi.PYLISTOBJECT_ITEMS_OFFSET], count * 8, value)
        obj.fields[abi.PYLISTOBJECT_LENGTH_OFFSET] += 1
        if isinstance(value, Object):
            assert value.alive and value.refs > 0
            value.refs += 1
        self.unlock()
        self.release(destination, token)

    def global_addr(self, name):
        # Frame maps are keyed by name; every other global is a zero cell.
        return name if name in self.maps else super().global_addr(name)

    def frame_enter(self, name, storage):
        count = abs(self.maps[name])
        handles = []
        for index in range(count):
            handle = object()
            self.roots[handle] = self.add(storage, index * 8)
            handles.append(handle)
        self.frames.append((storage, handles))

    def frame_leave(self, storage):
        owner, handles = self.frames.pop()
        assert owner is storage
        self.collect('unregister')
        for handle in handles:
            del self.roots[handle]

    def pin(self, value):
        assert value.alive
        value.leases += 1

    def take_pinned(self, slot, prior):
        value = self.read(slot, 0)
        if isinstance(value, Object):
            assert value.alive and value.leases > 0
            value.leases -= 1
        self.write(slot, 0, None)
        return value

    def take_slot(self, slot):
        # pcc_gc_take_slot: transfer the slot's owner; the one collector
        # pins nothing (item 2 (d)).
        value = self.read(slot, 0)
        if isinstance(value, Object):
            assert value.alive
        self.write(slot, 0, None)
        return value

    def store_root(self, slot, value):
        super().store_root(slot, value)
        if self.cleanup_error:
            self.error = (7, 'cleanup finalizer')

    def make(self, value, tag):
        obj = super().make(value, tag)
        if tag == abi.PY_TYPE_STR:
            # The native str header carries the UTF-8 byte length.
            obj.fields[abi.PYSTROBJECT_BYTE_LEN_OFFSET] = len(value.encode())
        return obj

    @staticmethod
    def strlen(value):
        # A str's bytes are NUL-terminated; strlen stops at the first NUL.
        text = value.value if isinstance(value, Object) else value
        return len(text.encode().split(b'\0', 1)[0])

    def name(self, value):
        assert value.alive and value.leases > 0
        return value

    def tuple_get(self, container, index):
        assert container.alive and container.leases > 0
        value = self.read(container, abi.PYTUPLEOBJECT_ITEMS_OFFSET + index * 8)
        if isinstance(value, Object):
            value.refs += 1
        return value

    def list_get(self, container, index):
        assert container.alive and container.leases > 0
        value = self.read(self.read(container, abi.PYLISTOBJECT_ITEMS_OFFSET), index * 8)
        if isinstance(value, Object):
            value.refs += 1
        return value

    def dict_get(self, container, key):
        # A NEW value, or NULL for a missing key. Comparing keys can run
        # Python code, so both operands need their owners.
        self.collect('callback')
        assert container.alive and container.leases > 0
        assert key.alive and key.leases > 0
        entries = self.read(container, abi.PYDICTOBJECT_ENTRIES_OFFSET)
        for index in range(self.read(container, abi.PYDICTOBJECT_ENTRIES_USED_OFFSET)):
            entry = index * abi.DICTENTRY_SIZE
            if self.unwrap(self.read(entries, entry + abi.DICTENTRY_KEY_OFFSET)) == key.value:
                value = self.read(entries, entry + abi.DICTENTRY_VALUE_OFFSET)
                if isinstance(value, Object):
                    value.refs += 1
                return value
        return None

    def publish_key(self, class_slot, key_slot, value_slot):
        name = self.read(key_slot, 0)
        self.collect('callback')
        assert not isinstance(name, Object) or name.alive and name.leases > 0
        cls, value = self.read(class_slot, 0), self.read(value_slot, 0)
        assert cls.alive and cls.leases > 0
        assert not isinstance(value, Object) or value.alive and value.leases > 0
        self.writes.append(self.unwrap(name))
        if self.fail_write:
            self.cleanup_error = True
            self.error = (2, 'publication failed')
            return -1
        if self.mutate_source:
            self.mutate_source = False
            source = self.read(self.caller, 8)
            if source.tag != abi.PY_TYPE_DICT:
                source = self.read(source, abi.PYINSTANCEOBJECT_FIELDS_OFFSET + 8)
            self.read(source, abi.PYDICTOBJECT_ENTRIES_OFFSET).fields.clear()
            self.write(source, abi.PYDICTOBJECT_ITEM_COUNT_OFFSET, 0)
            self.write(source, abi.PYDICTOBJECT_ENTRIES_USED_OFFSET, 0)
            self.collect('callback')
        namespace = self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET)
        namespace.fields[self.unwrap(name)] = value
        if isinstance(value, Object):
            value.refs += 1
        return 0

    def abort_class(self, slot):
        cls = self.read(slot, 0)
        self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields.clear()

    def class_new(self, name, bases, count):
        self.collect('callback')
        assert name.alive and name.leases > 0
        for index in range(count):
            assert self.read(bases, index * 8).alive
        return self.make_class(name.value)

    def own_member(self, cls, name):
        assert cls.alive and cls.leases > 0
        return int(name in self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields)

    def fill_cell(self, cls):
        # The __class__ cell is filled once the namespace is published and
        # before __set_name__ and __init_subclass__ can call a method.
        assert cls.alive and cls.leases > 0 and cls not in self.named
        assert '__classcell__' not in self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields
        return 0

    def set_names(self, cls):
        # type.__new__ calls the values' __set_name__ first.
        assert cls.alive and cls not in self.subclass_inits
        assert self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields
        self.named.append(cls)
        return 0

    def init_subclass(self, cls, keywords):
        # type.__new__ calls the parent's __init_subclass__ once the
        # namespace is published and before ABCMeta's step.
        assert cls.alive and cls not in self.abc_inits
        assert self.named[-1:] == [cls]
        assert self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields
        self.subclass_inits.append(cls)
        assert keywords is None or keywords.alive and keywords.leases > 0
        self.subclass_keywords.append(None if keywords is None else self.unwrap(keywords))
        return 0

    def init_abc(self, cls, names, count, root):
        # type(name, bases, ns) runs ABCMeta.__new__'s hook once the
        # namespace is published; a type() class passes no own names.
        assert cls.alive and not names and count == 0 and root == 0
        assert self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields
        assert self.subclass_inits[-1:] == [cls]
        self.abc_inits.append(cls)
        return 0

    def make_class(self, label='target', flags=0):
        cls = self.make(label, abi.PY_TYPE_CLASS)
        cls.fields.update({abi.PYOBJECTHEADER_FLAGS_OFFSET: flags,
            abi.PYCLASSOBJECT_N_FIELDS_OFFSET: 0,
            abi.PYCLASSOBJECT_ATTRS_OFFSET: Block()})
        return cls

    def source(self, items, subclass):
        if not subclass:
            return self.wrap(items)
        cls = self.make_class('DictSubclass', flags=(
            abi.PY_FLAG_CLASS_DICT_SUBCLASS | abi.PY_FLAG_CLASS_SLOTS_ONLY
        ))
        receiver = self.make('mapping', abi.PY_TYPE_USER_CLASS_START)
        receiver.fields[abi.PYINSTANCEOBJECT_CLS_OFFSET] = cls
        # No declared fields: the items follow the attribute dict's slot.
        receiver.fields[abi.PYINSTANCEOBJECT_FIELDS_OFFSET + 8] = self.wrap(items)
        return receiver

    def apply(self, items, subclass=False, raw=False):
        self.caller = self.input_roots((self.make_class(), self.source(items, subclass)))
        if raw:
            status = self.ns['py_class_apply_namespace_dict'](self.read(self.caller, 0), self.read(self.caller, 8))
        else:
            status = self.ns['_class_apply_namespace_bound'](self.caller, self.add(self.caller, 8), 0)
        assert len(self.roots) == 2 and self.depth == 0 and not self.frames
        assert all(obj.leases == (1000 if obj is self.none else 0) for obj in self.objects if obj.alive)
        cls = self.read(self.caller, 0)
        return status, {key: self.unwrap(value) for key, value in self.read(cls, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields.items()}


@pytest.mark.parametrize('phase', PHASES)
@pytest.mark.parametrize('subclass', (False, True))
@pytest.mark.parametrize('raw', (False, True))
def test_namespace_copy_owns_storage_snapshot_and_each_child(phase, subclass, raw):
    memory = NamespaceMemory(phase)
    memory.mutate_source = True
    assert memory.apply({'first': ('one',), 'second': ('two',)}, subclass, raw) == (0, {'first': ('one',), 'second': ('two',)})
    assert memory.error is None and memory.collections > 0


@pytest.mark.parametrize('phase', PHASES)
def test_type_constructor_keeps_name_bases_namespace_and_result(phase):
    memory = NamespaceMemory(phase)
    caller = memory.input_roots((memory.wrap('Created'), memory.wrap(()), memory.source({'value': ('kept',)}, True)))
    output = memory.ns['py_class_new_from_objects'](memory.read(caller, 0), memory.read(caller, 8), memory.read(caller, 16), None)
    assert output.alive and memory.error is None and memory.subclass_inits == memory.abc_inits == [output]
    assert memory.unwrap(memory.read(output, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields['value']) == ('kept',)
    assert len(memory.roots) == 3 and not memory.frames and memory.depth == 0
    assert all(obj.leases == (1000 if obj is memory.none else 0) for obj in memory.objects if obj.alive)


@pytest.mark.parametrize('phase', PHASES)
def test_explicit_metaclass_is_owned_before_the_namespace_and_hooks(phase):
    memory = NamespaceMemory(phase)
    keywords = {'tag': ('kept',)}
    caller = memory.input_roots((memory.make_class('Meta'), memory.wrap('Created'), memory.wrap(()),
                                 memory.source({'value': 1}, False), memory.wrap(keywords)))

    def set_meta(cls, meta):
        assert not memory.writes and not memory.subclass_inits
        memory.collect('callback')
        assert cls.alive and cls.leases > 0 and meta.alive and meta.leases > 0
        assert meta is memory.read(caller, 0)
        meta.refs += 1
        memory.write(cls, abi.PYCLASSOBJECT_METACLASS_OFFSET, meta)

    memory.ns['py_class_set_metaclass'] = set_meta
    output = memory.ns['_class_new_from_objects'](*(memory.read(caller, i * 8) for i in range(5)))
    assert output.alive and memory.error is None and memory.subclass_inits == memory.abc_inits == [output]
    assert memory.read(output, abi.PYCLASSOBJECT_METACLASS_OFFSET) is memory.read(caller, 0)
    assert memory.subclass_keywords == [keywords]
    assert len(memory.roots) == 5 and not memory.frames and memory.depth == 0
    assert all(obj.leases == (1000 if obj is memory.none else 0) for obj in memory.objects if obj.alive)


@pytest.mark.parametrize('phase', PHASES)
def test_type_constructor_rejects_a_name_with_nul_before_creating_a_class(phase):
    memory = NamespaceMemory(phase)
    caller = memory.input_roots((memory.wrap('A\0B'), memory.wrap(()), memory.source({'value': ('kept',)}, True)))
    output = memory.ns['py_class_new_from_objects'](memory.read(caller, 0), memory.read(caller, 8), memory.read(caller, 16), None)
    assert output is None and memory.error[0] == 2 and not memory.abc_inits
    assert not memory.subclass_inits
    assert not any(obj.tag == abi.PY_TYPE_CLASS and obj.value == 'A\0B' for obj in memory.objects)
    assert len(memory.roots) == 3 and not memory.frames and memory.depth == 0
    assert all(obj.leases == (1000 if obj is memory.none else 0) for obj in memory.objects if obj.alive)


@pytest.mark.parametrize('case', ('none', 'mapping', 'integer'))
def test_namespace_copy_rejects_non_dicts(case):
    memory = NamespaceMemory('release')
    mapping = memory.source({}, True)
    memory.read(mapping, abi.PYINSTANCEOBJECT_CLS_OFFSET).fields[abi.PYOBJECTHEADER_FLAGS_OFFSET] = 0
    value = memory.none if case == 'none' else 7 if case == 'integer' else mapping
    caller = memory.input_roots((memory.make_class(), value))
    status = memory.ns['_class_apply_namespace_bound'](caller, memory.add(caller, 8), 0)
    assert status == -1 and memory.error[0] == 3
    assert not memory.writes


@pytest.mark.parametrize('key', (1, None, ('key',), 'embedded\x00key'))
@pytest.mark.parametrize('phase', PHASES)
def test_namespace_copy_preserves_original_dictionary_keys(key, phase):
    memory = NamespaceMemory(phase)
    assert memory.apply({key: 'kept'}, True) == (0, {key: 'kept'})


@pytest.mark.parametrize('failure', (1, 2, 3, 4, 7, 10))
def test_namespace_copy_cleans_partial_input_ownership(failure):
    memory = NamespaceMemory('release', fail_copy=failure)
    status, _ = memory.apply({'first': 'one', 'second': 'two'}, True)
    assert status == -1 and memory.error is not None


def test_namespace_copy_cleans_each_failed_root_registration():
    successful = NamespaceMemory('register')
    assert successful.apply({'value': 'kept'}, True) == (0, {'value': 'kept'})
    assert successful.registrations > 0
    for registration in range(1, successful.registrations + 1):
        memory = NamespaceMemory('register', fail_register=registration)
        status, _ = memory.apply({'value': 'kept'}, True)
        assert memory.registrations >= registration
        assert status == -1 and memory.error is not None
        assert not memory.root_groups


def test_namespace_copy_preserves_publication_error_across_cleanup_finalizers():
    memory = NamespaceMemory('release')
    memory.fail_write = True
    status, _ = memory.apply({'value': 'kept'}, False)
    assert status == -1 and memory.error == (2, 'publication failed')


@pytest.mark.parametrize('phase', PHASES)
def test_empty_subclass_gets_owned_storage_without_protocol_calls(phase):
    memory = NamespaceMemory(phase)
    receiver = memory.source({}, True)
    receiver.fields[abi.PYINSTANCEOBJECT_FIELDS_OFFSET] = None
    caller = memory.input_roots((receiver, None))
    assert memory.ns['py_dict_storage_slots'](caller, memory.add(caller, 8)) == 0
    assert memory.unwrap(memory.read(caller, 8)) == {}
    assert memory.error is None and len(memory.roots) == 2
    assert all(obj.leases == (1000 if obj is memory.none else 0) for obj in memory.objects if obj.alive)


@pytest.mark.parametrize('phase', PHASES)
def test_type_constructor_copies_owned_nonempty_base_snapshot(phase):
    memory = NamespaceMemory(phase)
    bases = memory.new_tuple(2)
    memory.set_tuple(bases, 0, memory.make_class('left'))
    memory.set_tuple(bases, 1, memory.make_class('right'))
    caller = memory.input_roots((memory.wrap('Created'), bases, memory.source({'value': ('kept',)}, False)))
    output = memory.ns['py_class_new_from_objects'](memory.read(caller, 0), memory.read(caller, 8), memory.read(caller, 16), None)
    assert output.alive and memory.error is None and memory.subclass_inits == memory.abc_inits == [output]
    assert memory.unwrap(memory.read(output, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields['value']) == ('kept',)
    assert len(memory.roots) == 3 and not memory.frames


def test_type_constructor_rolls_back_unexposed_partial_namespace():
    memory = NamespaceMemory('release')
    memory.fail_write = True
    caller = memory.input_roots((memory.wrap('Created'), memory.wrap(()), memory.source({'value': ('kept',)}, True)))
    assert memory.ns['py_class_new_from_objects'](memory.read(caller, 0), memory.read(caller, 8), memory.read(caller, 16), None) is None
    assert memory.error == (2, 'publication failed')
    assert len(memory.roots) == 3 and not memory.frames
    for obj in memory.objects:
        if obj.alive and obj.tag == abi.PY_TYPE_CLASS and obj.value == 'Created':
            assert memory.read(obj, abi.PYCLASSOBJECT_ATTRS_OFFSET).fields == {}


def metadata_inputs(memory, binding):
    base = memory.make_class('base')
    original = memory.make_class('derived')
    base.fields[abi.PYCLASSOBJECT_ATTRS_OFFSET] = memory.wrap({'declaration': ('original',)})
    original.fields[abi.PYCLASSOBJECT_ATTRS_OFFSET] = memory.wrap(binding)
    mro = Block()
    mro.fields.update({0: original, 8: base})
    original.fields[abi.PYCLASSOBJECT_N_MRO_OFFSET] = 2
    original.fields[abi.PYCLASSOBJECT_MRO_OFFSET] = mro
    return memory.input_roots((original, None))


@pytest.mark.parametrize('phase', PHASES)
@pytest.mark.parametrize('binding,expected', (({}, ('original',)), ({'declaration': ('override',)}, ('override',)), ({'declaration': None}, None)))
def test_class_metadata_read_owns_current_mro_dictionary_and_result(phase, binding, expected):
    memory = NamespaceMemory(phase)
    caller = metadata_inputs(memory, binding)
    assert memory.ns['py_class_read_namespace_slots'](caller, 'declaration', memory.add(caller, 8)) == 0
    result = memory.read(caller, 8)
    assert isinstance(result, Object) and result.alive
    assert memory.unwrap(result) == expected
    assert memory.error is None and len(memory.roots) == 2
    assert all(obj.leases == (1000 if obj is memory.none else 0) for obj in memory.objects if obj.alive)


def test_class_metadata_absence_has_no_owner_or_exception():
    memory = NamespaceMemory('release')
    caller = metadata_inputs(memory, {})
    assert memory.ns['py_class_read_namespace_slots'](caller, 'missing', memory.add(caller, 8)) == 0
    assert memory.read(caller, 8) is None and memory.error is None
    assert len(memory.roots) == 2


@pytest.mark.parametrize('failure', (1, 2, 3, 4, 6))
def test_class_metadata_read_retires_partial_owners(failure):
    memory = NamespaceMemory('release', fail_copy=failure)
    caller = metadata_inputs(memory, {})
    assert memory.ns['py_class_read_namespace_slots'](caller, 'declaration', memory.add(caller, 8)) == -1
    assert memory.read(caller, 8) is None and memory.error is not None
    assert len(memory.roots) == 2 and memory.depth == 0
