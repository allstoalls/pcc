"""Run production module-state bodies against checked eight-byte pointer slots.

These host component tests prove the requested record extent and its readers,
not native codegen, concurrent publication, collector safety, or unregister /
m_clear / m_free lifecycle support (which this registry does not implement).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


RUNTIME = (
    Path(__file__).resolve().parents[2]
    / "pcc/runtime/py/py_capi_module_state_runtime.py"
)
# The functions that read a record's definition as a token.
TOKENS = RUNTIME.with_name("py_capi_slots_runtime.py")
TOKEN_READERS = ("pcc_capi_module_definition", "_module_token", "PyType_GetModuleByToken_DuringGC",
                 "PyType_GetModuleByDef")


class _Block:
    def __init__(self, size):
        self.size = size
        self.fields = {}
        self.alive = True


class _Memory:
    def __init__(self):
        self.head = _Block(8)
        self.globals = {"pcc_capi_module_states": self.head, "pcc_capi_slots_module_marker": object()}
        self.allocations = []
        self.fail_allocation = None
        self.freed = []
        self.decrefs = []
        self.attributes = []
        self.errors = []
        self.modules = []
        self.module_class = object()
        self.ns = dict(
            null=lambda: None,
            ptr_is_null=lambda ptr: ptr is None,
            ptr_eq=lambda left, right: left is right,
            is_tagged_int=lambda ptr: isinstance(ptr, int),
            global_addr=self.globals.__getitem__,
            int_to_ptr=lambda word: None if word == 0 else word,
            ptr_to_int=lambda ptr: 0 if ptr is None else ptr,
            atomic_load_i64=self.load_word,
            atomic_store_i64=self.store_word,
            atomic_cas_i64=self.publish,
            load_ptr=self.load,
            store_ptr=self.store,
            atomic_load_i32=self.acquire,
            load_i32=lambda ptr, off: self.load(ptr, off, 4, 0),
            load_i64=lambda ptr, off: self.load(ptr, off, 8, 0),
            store_i64=self.store,
            ptr_add=self.add,
            stack_alloc=_Block,
            PyMem_Calloc=self.calloc,
            PyMem_Free=self.free,
            PyErr_NoMemory=lambda: self.errors.append("NoMemory"),
            py_err_occurred=lambda: len(self.errors),
            pcc_capi_is_type_object=lambda obj: 1,
            pcc_capi_type_mro_at=lambda type_obj, index: type_obj if index == 0 else None,
            # One collector (item 2 (d)): a registered module is neither
            # queried for stability nor pinned, so neither name is provided.
            pcc_runtime_module_class=lambda: self.module_class,
            py_instance_new=self.new_module,
            PyModule_NewObject=self.named_module,
            py_instance_setattr=lambda *args: self.attributes.append(args),
            py_str_new=lambda name, length: name[:length],
            py_decref=self.decrefs.append,
            cstr=lambda text: text,
            strlen=len,
            call_void_ptr2=lambda fn, arg1, arg2: fn(arg1, arg2),
            call_i64_ptr3=lambda fn, arg1, arg2, arg3: fn(arg1, arg2, arg3),
            function_addr=lambda name: self.ns[name],
            PY_TYPE_CEXT_TAG_BASE=1000,
        )
        # Execute the real function bodies, not a copied registry algorithm.
        functions = [node for node in ast.parse(RUNTIME.read_text()).body if isinstance(node, ast.FunctionDef)]
        functions += [node for node in ast.parse(TOKENS.read_text()).body
                      if isinstance(node, ast.FunctionDef) and node.name in TOKEN_READERS]
        for node in functions:
            node.decorator_list = []
        code = ast.Module(
            body=[ast.ImportFrom(
                module="__future__", names=[ast.alias(name="annotations")], level=0
            ), *functions],
            type_ignores=[],
        )
        exec(compile(ast.fix_missing_locations(code), str(RUNTIME), "exec"), self.ns)

    def load_word(self, ptr, offset, order):
        assert order == "acquire"
        return self.load(ptr, offset, 8, 0)

    def store_word(self, ptr, offset, value, order):
        assert order == "release"
        self.store(ptr, offset, value)

    def publish(self, ptr, offset, expected, value, order, failure):
        assert ptr is self.head and offset == 0
        assert (order, failure) == ("acq_rel", "acquire")
        actual = self.load(ptr, offset, 8, 0)
        if actual == expected:
            self.store(ptr, offset, value)
        return actual

    def acquire(self, ptr, offset, order):
        assert order == "acquire"
        return self.load(ptr, offset, 4, 0)

    def add(self, ptr, offset):
        block, base = ptr if isinstance(ptr, tuple) else (ptr, 0)
        return block, base + offset

    def checked(self, ptr, offset, width):
        block, base = ptr if isinstance(ptr, tuple) else (ptr, 0)
        offset += base
        assert block.alive, "access to freed allocation"
        assert 0 <= offset and offset + width <= block.size, (
            f"access [{offset}, {offset + width}) exceeds {block.size}-byte allocation"
        )
        return block, offset

    def load(self, ptr, offset, width=8, default=None):
        block, offset = self.checked(ptr, offset, width)
        return block.fields.get(offset, default)

    def store(self, ptr, offset, value):
        block, offset = self.checked(ptr, offset, 8)
        block.fields[offset] = value

    def calloc(self, count, size):
        self.allocations.append((count, size))
        if len(self.allocations) == self.fail_allocation:
            return None
        return _Block(count * size)

    def free(self, ptr):
        assert ptr.alive and ptr not in self.freed
        ptr.alive = False
        self.freed.append(ptr)

    def new_module(self, cls):
        assert cls is self.module_class
        module = object()
        self.modules.append(module)
        return module

    def named_module(self, name):
        module = self.new_module(self.module_class)
        self.attributes.append((module, "__name__", name))
        return module

    def definition(self, size=16):
        definition = _Block(96)
        self.store(definition, 32, "bounds_demo")
        self.store(definition, 48, size)
        return definition

    def register(self, module, definition, state):
        return self.ns["pcc_capi_register_module_state"](module, definition, state)

    def find(self, module):
        return self.ns["pcc_capi_find_module_state"](module)


@pytest.mark.parametrize("prior", [False, True])
def test_competing_registration_preserves_both_states_and_roots(prior):
    memory = _Memory()
    first, second, earlier = object(), object(), object()
    modules = [first, second] + ([earlier] if prior else [])
    states = {module: _Block(16) for module in modules}
    if prior:
        assert memory.register(earlier, None, states[earlier]) == 0
    # Pause the first writer just after it prepared the next link. The
    # second registration must remain visible after the first returns.
    def after_link(ptr, offset, value):
        memory.store(ptr, offset, value)
        if offset == 24:
            memory.ns["store_ptr"] = memory.store
            assert memory.register(second, None, states[second]) == 0
            assert memory.ns["PyModule_GetState"](second) is states[second]

    memory.ns["store_ptr"] = after_link
    assert memory.register(first, None, states[first]) == 0
    for module in modules:
        assert memory.ns["PyModule_GetState"](module) is states[module]
    seen = []
    memory.ns["pcc_capi_visit_extension_module_state_roots"](
        lambda module, context: seen.append(module), None
    )
    assert seen == modules
    assert memory.allocations == [(1, 40)] * len(modules)
    assert memory.freed == memory.decrefs == []


def test_registration_allocates_all_five_slots_and_preserves_chain():
    memory = _Memory()
    modules = [object() for _ in range(3)]
    definitions = [memory.definition() for _ in modules]
    states = [_Block(16) for _ in modules]
    previous = None
    for module, definition, state in zip(modules, definitions, states):
        assert memory.register(module, definition, state) == 0
        node = memory.load(memory.head, 0)
        assert node.size == 40
        # attached@32 stays the allocator's zero until the loader attaches.
        assert node.fields == {0: module, 8: definition, 16: state, 24: previous}
        previous = node
    assert memory.allocations == [(1, 40)] * 3
    for module, definition, state in zip(modules, definitions, states):
        node = memory.find(module)
        assert memory.load(node, 8) is definition
        assert memory.ns["PyModule_GetState"](module) is state
        assert memory.ns["PyModule_GetDef"](module) is definition
    assert memory.find(object()) is None
    assert memory.ns["PyModule_GetState"](object()) is None
    assert memory.freed == []


@pytest.mark.parametrize("kind", ["null", "tagged", "object"])
def test_registration_records_every_module_kind_without_a_pin(kind):
    memory = _Memory()
    module = None if kind == "null" else 1 if kind == "tagged" else object()
    assert memory.register(module, None, None) == 0
    assert memory.find(module) is memory.load(memory.head, 0)
    assert memory.ns["PyModule_GetState"](module) is None


@pytest.mark.parametrize("existing", [False, True])
def test_failed_record_allocation_does_not_publish_or_take_ownership(existing):
    memory = _Memory()
    if existing:
        assert memory.register(object(), memory.definition(), _Block(16)) == 0
    head = memory.load(memory.head, 0)
    fields = dict(head.fields) if head is not None else None
    memory.fail_allocation = len(memory.allocations) + 1
    module, definition, state = object(), memory.definition(), _Block(16)
    assert memory.register(module, definition, state) == -1
    assert memory.load(memory.head, 0) is head
    assert (dict(head.fields) if head is not None else None) == fields
    assert memory.decrefs == memory.freed == []
    assert memory.errors == []
    assert state.alive


def test_root_visitor_reads_every_next_and_definition_and_traverse_context():
    memory = _Memory()
    seen = []
    expected = []
    context = object()
    for _ in range(3):
        module, referent = object(), object()
        definition = memory.definition()

        def traverse(actual_module, visit, visit_context, module=module, ref=referent):
            assert actual_module is module
            assert visit(None, visit_context) == 0
            assert visit(ref, visit_context) == 0
            return 0

        memory.store(definition, 72, traverse)
        assert memory.register(module, definition, _Block(16)) == 0
        expected[0:0] = [(module, context), (referent, context)]
    # A record with null fields still has a readable link to the rest of the list.
    assert memory.register(None, None, None) == 0
    memory.ns["pcc_capi_visit_extension_module_state_roots"](
        lambda obj, ctx: seen.append((obj, ctx)), context
    )
    assert seen == expected
    memory.ns["pcc_capi_visit_extension_module_state_roots"](None, context)
    assert seen == expected


@pytest.mark.parametrize("has_state", [True, False])
def test_type_module_by_definition_reads_the_registered_definition_field(has_state):
    memory = _Memory()
    definition, module = memory.definition(), object()
    state = _Block(16) if has_state else None
    assert memory.register(module, definition, state) == 0
    type_obj, table, count = _Block(400), _Block(8), _Block(8)
    memory.store(type_obj, 392, memory.ns["PY_TYPE_CEXT_TAG_BASE"])
    memory.store(table, 0, module)
    memory.store(count, 0, 1)
    memory.globals.update(pcc_capi_cext_type_modules=table, pcc_capi_cext_type_count=count)
    # The registry's first chunk, as pcc_capi_cext_type_module_slot finds it.
    memory.ns["pcc_capi_cext_type_module_slot"] = lambda index: memory.add(table, index * 8)
    assert memory.ns["PyType_GetModuleByDef"](type_obj, definition) is module
    assert memory.ns["PyType_GetModuleState"](type_obj) is state
    assert not memory.errors
    memory.ns["_type_error"] = memory.errors.append
    memory.store(table, 0, None)
    assert memory.ns["PyType_GetModuleState"](type_obj) is None
    assert memory.errors == ["type has no associated module"]


def test_registration_publishes_type_and_module_in_separate_steps():
    from tests.python.runtime_body_model import RUNTIME as runtime_dir, load_functions

    memory = _Memory()
    ns = memory.ns
    module, definition = object(), memory.definition()
    assert memory.register(module, definition, _Block(16)) == 0
    type_obj, slot, count = _Block(400), _Block(8), _Block(8)
    memory.globals["pcc_capi_cext_type_count"] = count
    memory.store(count, 0, 1)
    memory.store(type_obj, 392, ns["PY_TYPE_CEXT_TAG_BASE"])
    events = []

    def tag_read(ptr, offset, order):
        if ptr is type_obj:
            assert offset == 392
            events.append("type")
        return memory.acquire(ptr, offset, order)

    def read(ptr, offset, order):
        if ptr is slot:
            events.append("module")
        return memory.load_word(ptr, offset, order)

    def publish(ptr, offset, value, order):
        assert ptr is slot and offset == 0 and value is module
        events.append("publish")
        memory.store_word(ptr, offset, value, order)

    ns.update(pcc_capi_is_type_object=lambda _: 1, pcc_capi_type_has_class=lambda _: 0,
              pcc_capi_cext_type_module_slot=lambda index: slot if index == 0 else None,
              py_incref=lambda value: events.append(value), atomic_load_i32=tag_read,
              atomic_store_i64=publish, atomic_load_i64=read)
    name = "pcc_capi_type_object_is_callable"
    load_functions(runtime_dir / "py_capi_cext_runtime.py", {name}, ns)
    assert ns[name](type_obj) == 1
    assert ns["_attach_type_module"](type_obj, module) is type_obj
    assert ns["PyType_GetModule"](type_obj) is module
    assert ns["PyType_GetModuleByDef"](type_obj, definition) is module
    assert events == ["type", "type", module, "publish", "type", "module", "type", "module"]


def test_module_creation_allocates_state_then_complete_record():
    memory = _Memory()
    definition = memory.definition(40)
    module = memory.ns["PyModule_Create2"](definition, 0)
    assert module is memory.modules[0]
    assert memory.allocations == [(1, 40), (1, 40)]
    node = memory.find(module)
    state = memory.ns["PyModule_GetState"](module)
    assert state.size == 40 and state.fields == {}
    assert node.fields == {0: module, 8: definition, 16: state, 24: None}
    assert memory.errors == memory.freed == []
    assert memory.attributes == [(module, "__name__", "bounds_demo")]


@pytest.mark.parametrize("failure", [1, 2])
def test_module_creation_allocation_failure_releases_only_owned_state(failure):
    memory = _Memory()
    definition = memory.definition(40)
    memory.fail_allocation = failure
    assert memory.ns["PyModule_Create2"](definition, 0) is None
    assert memory.allocations == [(1, 40), (1, 40)][:failure]
    assert memory.load(memory.head, 0) is None
    assert memory.errors == ["NoMemory"]
    # The module keeps its own reference to the name text.
    assert memory.decrefs == ["bounds_demo", *memory.modules]
    assert len(memory.freed) == failure - 1
    if memory.freed:
        assert memory.freed[0].size == 40 and not memory.freed[0].alive
    assert memory.attributes == [(memory.modules[0], "__name__", "bounds_demo")]


@pytest.mark.parametrize("size", [0, -1])
def test_nonpositive_module_state_records_definition_without_state(size):
    # PyModule_GetDef and PyState_FindModule need every created module's def.
    memory = _Memory()
    definition = memory.definition(size)
    module = memory.ns["PyModule_Create2"](definition, 0)
    assert module is memory.modules[0]
    assert memory.allocations == [(1, 40)]
    node = memory.find(module)
    assert node.fields == {0: module, 8: definition, 16: None, 24: None}
    assert memory.ns["PyModule_GetState"](module) is None
    assert memory.ns["PyModule_GetDef"](module) is definition


def test_find_module_returns_only_attached_single_phase_modules():
    memory = _Memory()
    definition = memory.definition(0)
    first = memory.ns["PyModule_Create2"](definition, 0)
    second = memory.ns["PyModule_Create2"](definition, 0)
    find = memory.ns["PyState_FindModule"]
    # Before the loader attaches it, as inside PyInit, nothing is found.
    assert find(definition) is None
    memory.ns["pcc_capi_state_attach_module"](first)
    load_i64 = memory.ns["load_i64"]
    assert load_i64(memory.find(first), 32) == 1
    assert load_i64(memory.find(second), 32) == 0
    assert find(definition) is first
    assert find(None) is None
    assert find(memory.definition(0)) is None
    # A multi-phase definition (m_slots@64 set) is never looked up.
    memory.store(definition, 64, object())
    assert find(definition) is None
    assert memory.ns["PyModule_GetDef"](object()) is None
    assert memory.errors == []
