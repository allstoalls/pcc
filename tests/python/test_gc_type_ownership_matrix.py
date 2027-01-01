"""Compare what the runtime registers, visits and releases for every managed type.

The cycle collector depends on three places that nothing else ties together:

* the constructor registers the object (``py_gc_track``),
* the slot visitor reports the references that the object owns,
* a deallocator gives those references back, after the last ordinary release
  or from the collector, which empties the slots first.

A type that one of them forgets leaks its cycles, and a slot that they count
differently leaks or is freed too early. This module runs the runtime's own
functions over a small word memory. Every word of an object holds a child of
its own, so a slot that only one side knows is reported by its offset, and no
table of offsets is repeated here.

A new ``PY_TYPE_`` tag needs a ``Layout`` below, or an entry in ``NO_LAYOUT``.
"""
from __future__ import annotations

import ast
import builtins
import functools
import re
from collections import Counter
from dataclasses import dataclass, field

import pytest

from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS
from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import RUNTIME, _module_functions, load_functions


# One worker makes the comparison of the current source once.
pytestmark = pytest.mark.xdist_group("gc-type-ownership-matrix")

COLLECTOR = "freestanding_gc_cycle_collector.py"
VISITOR = "freestanding_gc_object_slots.py"
SWEEP = "freestanding_gc_sweep_slots.py"
DEALLOC = "py_obj_dealloc.py"

# ---- what is known to differ ------------------------------------------------

# A reference that a type owns without reporting it. No cycle runs through it
# while its possible targets own nothing, which is checked for these tags.
UNREPORTED_LEAF = {
    ("THREAD_CONDITION", "48"): ("THREAD_LOCK", "THREAD_RLOCK"),
}

# Tags without an object that the collector could free.
NO_LAYOUT = {
    "NONE": "immortal singleton",
    "BOOL": "immortal singletons",
    "ELLIPSIS": "immortal singleton",
    "NOTIMPLEMENTED": "immortal singleton",
    "USER": "lower bound of the user tags",
    "CEXT_TAG_BASE": "extension types bring their own traverse, clear and dealloc",
}

# Its visitor and its deallocator both read the object's own descriptor:
# tests/python/test_gc_described_layout_lifecycle.py.
DESCRIBED = "DESCRIBED_LAYOUT"

# Functions that make an object of an owning type without registering it.
UNREGISTERED_ON_PURPOSE = {
    ("py_tuple.py", "py_tuple_new"): "empty; py_tuple_set_item registers it with the first item that needs it",
    ("py_substrate.py", "py_subs_object_root"): "the class object lives as long as the process",
    ("py_file.py", "_std_stream_new"): "the standard streams live as long as the process",
    ("py_deferred_counts.py", "pcc_rt_deferred_alloc"): "the first settling of counts that it survives registers it",
    ("py_dlpack_runtime.py", "pcc_dlpack_metal_capsule_new"): "a DLManagedTensor; its word at 8 is a device type",
}


# ---- the runtime's source ---------------------------------------------------

class Sources:
    """The runtime's modules, some of them replaced by an edited copy."""

    def __init__(self, folder=None, edits=()):
        self.edited = {}
        for file, old, new in edits:
            text = self.path(file).read_text(encoding="utf-8")
            assert text.count(old) == 1, f"{file} has {text.count(old)} times: {old}"
            # A name of its own for each step: the readers cache by path.
            copy = folder / f"{len(list(folder.iterdir()))}_{file}"
            copy.write_text(text.replace(old, new), encoding="utf-8")
            self.edited[file] = copy

    def path(self, file):
        return self.edited.get(file, RUNTIME / file)

    def functions(self, file):
        return _module_functions(str(self.path(file)))

    @functools.cached_property
    def machine(self):
        """All of BODIES and the deallocators of the same modules."""
        return Machine(self, {
            file: [*names, *(name for name in self.functions(file) if name.startswith("py_dealloc_"))]
            for file, names in BODIES.items()})

    @functools.cached_property
    def dispatch(self):
        """The dispatches alone: their deallocators are recorded."""
        return Machine(self, {DEALLOC: ["_dealloc_dispatch"], COLLECTOR: ["_dealloc_unreachable"]})


# ---- a machine that runs it --------------------------------------------------

# The bodies that run. Every other call is recorded with its arguments, so a
# deallocator that begins to release a slot through a new helper is reported as
# one that keeps the slot, until the helper is named here.
BODIES = {
    VISITOR: ["pcc_gc_visit_object_slots", "pcc_gc_visit_object_slots_slice", "_visit_slot", "_has_no_pointer_slots"],
    SWEEP: ["pcc_gc_cycle_clear_referents", "pcc_gc_cycle_clear_slot", "pcc_gc_clear_container_metadata",
            "pcc_gc_cycle_direct_dispose_tag"],
    COLLECTOR: ["_dealloc_unreachable", "_maybe_finalize_unreachable", "_prepare_memoryview_exports",
                "_retain_exported_views"],
    DEALLOC: ["_dealloc_dispatch"],
    "py_class_create.py": ["_descriptor_release_slot", "py_descriptor_dealloc", "py_class_dealloc",
                           "py_instance_dealloc", "_dealloc_ptr_is_instance"],
    "py_class.py": ["_ptr_is_class_of_validated_instance", "_instance_reserved_owner_slot",
                    "_instance_builtin_payload_slot", "_instance_storage_slot_count"],
    "py_memoryview_runtime.py": ["pcc_memoryview_gc_has_exports", "pcc_memoryview_gc_prepare_clear", "_tag",
                                 "_export_storage", "_count_export"],
    "py_capi_buffer_runtime.py": ["_managed_buffer", "pcc_capi_managed_buffer_take",
                                  "pcc_capi_managed_buffer_drop_record"],
    "py_capi_misc_runtime.py": ["PyBuffer_Release"],
    "py_obj_stubs.py": ["py_bytearray_view_export"],
    "py_virtual_thread_runtime.py": ["_channel_ring_slot"],
    "py_dunder.py": ["py_user_del_pending", "py_user_del_dispatch"],
    "py_file.py": ["py_file_finalize_pending", "py_file_finalize", "_file_close", "_file_lower", "_file_foreign",
                   "_file_std_fd_plus1", "_type_of", "_file_clear_decoder"],
    "py_coroutine.py": [], "py_exc_objects.py": [], "py_func.py": [], "py_gen.py": [], "py_iter.py": [],
    "py_threading.py": [], "py_weakref.py": [],
}

# Calls that only observe, or that guard what follows them. The collector needs
# no lock and no frame: it prepares an object while the world stands.
QUIET = {
    "_bytearray_lock", "_bytearray_unlock", "pcc_gc_frame_enter_local", "pcc_gc_frame_leave_local",
    "pcc_diagnostics_runtime_log_event_code", "_debug_check_dict_dealloc_slot", "pcc_gc_release_nonterminal_tail",
    "pcc_capi_is_cext_type_tag", "pcc_capi_visit_cext_object_slots_i64", "pcc_capi_dealloc_cext_object",
    "pcc_thread_world_stop_epoch_held", "pcc_errno_set", "pcc_gc_cycle_is_unreachable",
    # The last release counts a file once while it closes it.
    "pcc_refcount_incref", "pcc_refcount_decref",
    "pcc_current_thread_id", "py_virtual_thread_current_identity",
    # No layout is a generator with something left to run: the last release
    # finalizes one before its deallocator, which is what this module compares.
    "py_gen_finalize_pending",
}

WORD = 8
FILLED = 256          # every word of an object below this offset holds a child
SELF = 0x10000
CHILDREN = 0x100000   # children and raw arrays, each with 4096 bytes of its own
DUMMY = 0xD000        # the key of a deleted set entry


class Machine:
    """Word memory for one object and everything that it names."""

    def __init__(self, sources, bodies):
        self.reset()
        self.namespace = self.primitives()
        for file, names in bodies.items():
            load_functions(sources.path(file), names, self.namespace, local_helpers=False)
        for function in list(self.namespace.values()):
            for name in getattr(getattr(function, "__code__", None), "co_names", ()):
                if name not in self.namespace and not hasattr(builtins, name):
                    self.namespace[name] = self.recorder(name)

    def __getitem__(self, name):
        return self.namespace[name]

    def reset(self):
        self.words = {}
        self.labels = {}
        self.released = []
        self.temporary = Counter()
        self.effects = []
        self.next = CHILDREN
        return self

    def region(self, label):
        address = self.next
        self.next += 0x1000
        self.labels[address] = label
        return address

    def label(self, value):
        if not isinstance(value, int):
            return getattr(value, "__name__", value)
        if SELF <= value < SELF + 0x1000:
            return "self" if value == SELF else f"self+{value - SELF}"
        base = value & ~0xFFF
        if base in self.labels:
            return self.labels[base] if value == base else f"{self.labels[base]}+{value - base}"
        return value

    def load(self, address, offset=0, order=None):
        return self.words.get(address + offset, 0)

    def store(self, address, offset, value, order=None):
        self.words[address + offset] = value

    def retain(self, value):
        if value != 0 and value & 1 == 0:
            self.temporary[value] += 1
        self.effects.append(("py_incref", self.label(value)))

    def release(self, value):
        if value != 0 and value & 1 == 0:
            # Temporary close/callback owners are not original graph slots;
            # match their explicit acquire against the corresponding drop.
            if self.temporary[value]>0:
                self.temporary[value]-=1
            else:
                self.released.append(self.label(value))

    def add(self, operation, address, offset, value, order):
        old = self.load(address, offset)
        self.store(address, offset, {"or": old | value, "add": old + value}[operation])
        return old

    def store_owned(self, owner, slot, value):
        old = self.load(slot)
        self.store(slot, 0, value)
        self.release(old)

    def recorder(self, name):
        answers = {
            "pcc_gc_release_nonterminal_tail": lambda items, count: count,
            "pcc_gc_cycle_is_unreachable": lambda child: 1,
            "pcc_capi_cext_type_for_object": lambda obj: (
                obj if self.load(obj, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET) >= abi.PY_TYPE_CEXT_TAG_BASE else 0
            ),
        }

        def call(*arguments):
            if name not in QUIET:
                self.effects.append((name, *map(self.label, arguments)))
            return answers[name](*arguments) if name in answers else 0

        call.__name__ = name
        return call

    def primitives(self):
        loads = dict.fromkeys(("load_ptr", "load_i64", "load_i32", "load_i8", "atomic_load_i64", "atomic_load_i32"),
                              self.load)
        stores = dict.fromkeys(("store_ptr", "store_i64", "store_i32", "store_i8"), self.store)
        return {
            **loads, **stores, "atomic_rmw_i32": self.add, "atomic_rmw_i64": self.add,
            "i64": int, "c_ptr": int, "cstr": lambda text: text, "null": lambda: 0, "int_to_ptr": int,
            "ptr_is_null": lambda value: int(value == 0), "ptr_eq": lambda a, b: int(a == b),
            "ptr_add": lambda address, distance: address + distance, "is_tagged_int": lambda value: value & 1,
            "abi_constant": ABI_CONSTANTS.__getitem__,
            "global_load_ptr": lambda name: DUMMY if name == "py_set_dummy" else 0,
            "stack_alloc": lambda size: self.region("stack"),
            "global_addr": lambda name: self.region("global " + name),
            "call_void_ptr_i64_ptr": lambda function, slot, role, context: function(slot, role, context),
            "pcc_gc_load_ptr": lambda owner, slot: self.load(slot),
            "pcc_gc_store_ptr": self.store_owned, "pcc_gc_store_field_ptr": self.store_owned,
            "py_incref": self.retain, "py_decref": self.release, "py_decref_extern": self.release,
            # Its transaction has its own test, test_class_metaclass_retirement.py.
            "pcc_class_retire_metaclass":
                lambda cls: self.store_owned(cls, cls + abi.PYCLASSOBJECT_METACLASS_OFFSET, 0),
        }


# ---- the objects ------------------------------------------------------------

@dataclass(frozen=True)
class Layout:
    """How to make an object of a type: a child in every word, except these."""

    type: str
    variant: str = ""
    flags: int = 0
    numbers: dict = field(default_factory=dict)   # words that are counts, kinds or states
    arrays: dict = field(default_factory=dict)    # offset: (count, stride, places of the references)
    prepare: object = None                        # what else the memory has to hold

    @property
    def name(self):
        return self.type + (f" ({self.variant})" if self.variant else "")

    @property
    def tag(self):
        return getattr(abi, "PY_TYPE_" + self.type)

    def build(self, sources):
        machine = sources.machine.reset()
        for offset in range(16, FILLED, WORD):
            machine.words[SELF + offset] = machine.region(str(offset))
        for offset, (count, stride, places) in self.arrays.items():
            array = machine.words[SELF + offset] = machine.region(f"array at {offset}")
            for index in range(count):
                for place in places:
                    machine.words[array + index * stride + place] = machine.region(f"{offset}[{index}].{place}")
        for offset, number in self.numbers.items():
            machine.words[SELF + offset] = number
        machine.words[SELF + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET] = self.tag
        machine.words[SELF + abi.PYOBJECTHEADER_FLAGS_OFFSET] = self.flags
        if self.prepare is not None:
            self.prepare(machine)
        return machine


def _class_of_instance(machine):
    """Two fields, the reserved owner and a builtin payload."""
    cls = machine.load(SELF, abi.PYINSTANCEOBJECT_CLS_OFFSET)
    machine.store(cls, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, abi.PY_TYPE_CLASS)
    machine.store(cls, abi.PYCLASSOBJECT_N_FIELDS_OFFSET, 2)
    machine.store(cls, abi.PYCLASSOBJECT_INSTANCE_SIZE_OFFSET, abi.PYINSTANCEOBJECT_FIELDS_OFFSET + 4 * WORD)


def _view_of_bytearray(machine):
    base = machine.load(SELF, abi.PYMEMORYVIEWOBJECT_BASE_OFFSET)
    machine.store(base, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, abi.PY_TYPE_BYTEARRAY)
    machine.store(base, abi.PYBYTEARRAYOBJECT_EXPORTS_OFFSET, 1)


def _managed_buffer_record(machine):
    # Py_buffer.obj is the actual returned owner. The record stores an alias
    # to the one counted field until the release cut transfers it back.
    owner = machine.load(SELF, 16)
    record = machine.load(SELF, 24)
    machine.store(owner, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, abi.PY_TYPE_CEXT_TAG_BASE)
    machine.store(record, 8, owner)
    machine.store(SELF, 32, 0)  # no authenticated runtime view lease for a C owner


def _continuation_frame(machine):
    chunk = machine.load(SELF, 24)
    slots = machine.region("slots")
    machine.store(chunk, 8, 2)
    machine.store(chunk, 16, slots)
    machine.store(chunk, 24, machine.region("root node"))
    for index in range(2):
        machine.store(slots, index * WORD, machine.region(f"slots[{index}]"))


def _set_with_holes(machine):
    entries = machine.load(SELF, 40)
    machine.store(entries, 1 * 16 + 8, DUMMY)
    machine.store(entries, 2 * 16 + 8, 0)


def _file_over_its_buffer(machine):
    """Both files name the one C stream."""
    lower = machine.load(SELF, 56)
    machine.store(lower, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, abi.PY_TYPE_FILE)
    machine.store(lower, 16, machine.load(SELF, 16))
    # The sequential disposal layout has no in-flight operation on either
    # layer. These are scalar lease words, not synthetic pointer children.
    machine.store(lower,72,0)
    for file in (SELF,lower):
        machine.store(file,80,0)
        machine.store(file,84,0)
        machine.store(file,88,0)


LAYOUTS = [
    Layout("LIST", numbers={abi.PYLISTOBJECT_LENGTH_OFFSET: 2},
           arrays={abi.PYLISTOBJECT_ITEMS_OFFSET: (2, WORD, (0,))}),
    Layout("TUPLE", numbers={abi.PYTUPLEOBJECT_LEN_OFFSET: 2}),
    Layout("DICT", numbers={24: 2, abi.PYDICTOBJECT_ENTRIES_USED_OFFSET: 2},
           arrays={abi.PYDICTOBJECT_INDICES_OFFSET: (2, WORD, ()), abi.PYDICTOBJECT_ENTRIES_OFFSET: (
               2, abi.DICTENTRY_SIZE, (abi.DICTENTRY_KEY_OFFSET, abi.DICTENTRY_VALUE_OFFSET))}),
    Layout("SET", numbers={24: 3}, arrays={40: (3, 16, (8,))}, prepare=_set_with_holes),
    Layout("FUNC"),
    Layout("CLASS",
           numbers={abi.PYCLASSOBJECT_N_BASES_OFFSET: 2, abi.PYCLASSOBJECT_N_MRO_OFFSET: 2,
                    abi.PYCLASSOBJECT_N_METHODS_OFFSET: 1, abi.PYCLASSOBJECT_N_FIELDS_OFFSET: 0},
           arrays={abi.PYCLASSOBJECT_BASES_OFFSET: (2, WORD, (0,)), abi.PYCLASSOBJECT_MRO_OFFSET: (2, WORD, (0,)),
                   abi.PYCLASSOBJECT_METHODS_OFFSET: (1, abi.PYCLASSMETHOD_SIZE, (abi.PYCLASSMETHOD_FUNC_OFFSET,))}),
    Layout("INSTANCE", prepare=_class_of_instance),
    Layout("USER_CLASS_START", "an instance of a user class", prepare=_class_of_instance),
    Layout("VALUEBOX", prepare=_class_of_instance),
    Layout("EXC", numbers={56: 0}),
    Layout("FILE", "text over its buffer", numbers={24: 0, 32: 0}, prepare=_file_over_its_buffer),
    Layout("ITER"),
    Layout("ITER", "over a dict", flags=abi.PY_FLAG_ITER_DICT),
    Layout("ITER", "over a set", flags=abi.PY_FLAG_ITER_SET),
    Layout("GEN"),
    Layout("GEN", "with its frame inside", flags=abi.PY_FLAG_GEN_INLINE_FRAME,
           numbers={abi.PYINLINEGENOBJECT_LENGTH_OFFSET: 2}),
    Layout("COROUTINE"),
    Layout("CONTINUATION", numbers={32: 0}, prepare=_continuation_frame),
    Layout("TASK"),
    Layout("VIRTUAL_THREAD"),
    Layout("VTHREAD_CHANNEL", "core", numbers={16: 0, 24: 2, 88: 0, 96: 0, 104: 0, 112: 0, 120: 0}),
    Layout("VTHREAD_CHANNEL", "sender", numbers={16: 1}),
    Layout("VTHREAD_CHANNEL", "receiver", numbers={16: 2}),
    Layout("PROPERTY"),
    Layout("CLASSMETHOD"),
    Layout("STATICMETHOD"),
    Layout("MEMORYVIEW", numbers={abi.PYMEMORYVIEWOBJECT_EXPORTS_OFFSET: 0}, prepare=_view_of_bytearray),
    Layout("MANAGED_BUFFER", prepare=_managed_buffer_record),
    Layout("THREAD", numbers={56: 0}),
    Layout("WEAKREF"),
    # These own no managed object, apart from UNREPORTED_LEAF.
    *map(Layout, ("INT", "FLOAT", "STR", "COMPLEX", "BYTES", "BYTEARRAY", "CPY_HANDLE", "THREAD_LOCK", "THREAD_RLOCK",
                  "THREAD_EVENT", "THREAD_CONDITION", "THREAD_SEMAPHORE")),
]
TYPES = {layout.type for layout in LAYOUTS}


# ---- the three places ---------------------------------------------------------

def counted(layout, sources):
    """The references that the visitor reports as owned."""
    machine = layout.build(sources)
    seen = []
    machine["pcc_gc_visit_object_slots"](
        SELF, lambda slot, role, context: seen.append((machine.label(machine.load(slot)), role)), 0)
    # 1 is an owned slot that the collector empties, 2 one that only the
    # deallocator releases, 3 a borrowed or derived one.
    return [label for label, role in seen if role in (1, 2)]


def ordinary_end(layout, sources):
    """The machine after the last ordinary release of the object."""
    machine = layout.build(sources)
    machine["_dealloc_dispatch"](SELF, layout.tag)
    return machine


def collected_end(layout, sources):
    """The machine after the collector finalized, prepared, emptied and freed the object."""
    machine = layout.build(sources)
    batch, node = machine.region("batch"), machine.region("node")
    machine.store(batch, 0, node)
    machine.store(node, 0, SELF)
    machine.store(SELF, abi.PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
    if machine["py_user_del_pending"](SELF) != 0:
        hold = machine.region("hold")
        machine.store(hold, 0, SELF)
        assert machine["_maybe_finalize_unreachable"](hold, 1) == 1
        # Otherwise the collector keeps the object and what it reaches.
        assert machine["py_user_del_pending"](SELF) == 0
    if layout.type == "MANAGED_BUFFER":
        # The actual resource helpers run before ordinary slot clear/free.
        # The callback-window schedule has its own source proof and native test.
        record = machine["pcc_capi_managed_buffer_take"](SELF)
        machine["pcc_capi_managed_buffer_drop_record"](record)
    machine["_prepare_memoryview_exports"](batch, 1)
    machine["pcc_gc_cycle_clear_referents"](SELF)
    machine.store(SELF, abi.PYOBJECTHEADER_REFCOUNT_OFFSET, 0)
    machine["_dealloc_unreachable"](SELF)
    return machine


def traces(machine):
    """What the end of the object did besides releasing its references: the
    other calls, and what the words of its children hold."""
    children = Counter()
    for address, value in machine.words.items():
        label = str(machine.label(address))
        if address >= CHILDREN and label.partition("+")[0].isdigit():
            children[f"{label} = {machine.label(value)}"] += 1
    return Counter(map(str, machine.effects)), children


def disposed_by_collector(tag, sources):
    return sources.machine["pcc_gc_cycle_direct_dispose_tag"](tag) != 0


def deallocator(tag, sources, name, *arguments):
    """The functions that a dispatch hands an object of the tag to."""
    machine = sources.dispatch.reset()
    machine.store(SELF, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET, tag)
    machine[name](SELF, *arguments)
    return [effect[0] for effect in machine.effects]


@dataclass(frozen=True)
class Site:
    file: str
    function: str
    type: str
    registered: bool


def construction_sites(sources):
    """Every function that makes an object of a known type, and whether it is registered."""
    return [site for path in sorted(RUNTIME.glob("*.py")) for site in _sites(path.name, sources.path(path.name))]


@functools.lru_cache(maxsize=None)
def _sites(file, path):
    if re.search(r"pcc_gc_alloc\(|_alloc_obj\(|store_i32\(.*PY_TYPE_", path.read_text(encoding="utf-8")) is None:
        return []
    functions = _module_functions(str(path))
    made, calls = {}, {}
    for name, node in functions.items():
        named = [call for call in ast.walk(node) if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)]
        calls[name] = {call.func.id for call in named}
        made[name] = sorted(set(_made_types(named, node)))

    @functools.cache
    def reached(name):
        """The functions of the module that a call of ``name`` can run."""
        found, waiting = set(), [name]
        while waiting:
            function = waiting.pop()
            if function in calls and function not in found:
                found.add(function)
                waiting.extend(calls[function])
        return found

    def registers(name):
        # Itself, or through a helper. A helper that makes an object may well
        # register that one, which says nothing about the object at hand.
        # A retagging wrapper returns the exact instance allocated and
        # registered by its inner constructor. Do not mistake an arbitrary
        # call to another constructor for registration of a different value.
        if file == "py_class.py" and name == "py_valuebox_new":
            body = ast.unparse(functions[name])
            expected = """@c_abi_export('py_valuebox_new')
def py_valuebox_new(cls) -> c_ptr:
    box = py_instance_new(cls)
    if ptr_is_null(box) != 0:
        return null()
    store_i32(box, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_VALUEBOX)
    return ptr_add(box, 0)"""
            if body == expected:
                return registers("py_instance_new")
        helpers = (callee for callee in calls[name] if callee in calls)
        return "py_gc_track" in calls[name] or any(
            "py_gc_track" in calls[inner] for helper in helpers
            if not any(made[function] for function in reached(helper)) for inner in reached(helper))

    def is_registered(name, seen=()):
        # In the function that makes it, or else in each of its callers.
        if registers(name):
            return True
        callers = [caller for caller in calls if name in calls[caller] and caller not in (name, *seen)]
        exported = bool(functions[name].decorator_list)
        return bool(callers) and not exported and all(is_registered(caller, (*seen, name)) for caller in callers)

    return [Site(file, name, type_name, is_registered(name)) for name, types in made.items() for type_name in types]


def _made_types(calls, function):
    """The tags that the calls of a function give to a new object."""
    # Resolve an unambiguously bound class allocation tag, including the
    # acquire-load introduced when layout is sealed before allocation.
    assignments = {}
    for node in ast.walk(function):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            assignments.setdefault(node.target.id, []).append(node.value)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assignments.setdefault(target.id, []).append(node.value)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            assignments.setdefault(node.target.id, []).append(None)
    class_tags = set()
    for name, values in assignments.items():
        if len(values) != 1 or not isinstance(values[0], ast.Call):
            continue
        call = values[0]
        if (ast.unparse(call.func) == "atomic_load_i32"
                and len(call.args) == 3 and ast.unparse(call.args[0]) == "cls"
                and ast.unparse(call.args[1]) == "PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET"
                and isinstance(call.args[2], ast.Constant) and call.args[2].value == "acquire"):
            class_tags.add(name)
    for call in calls:
        where = {"pcc_gc_alloc": 1, "_alloc_obj": 0, "store_i32": 2}.get(call.func.id)
        if where is None or len(call.args) <= where:
            continue
        if call.func.id == "store_i32" and ast.unparse(call.args[1]) not in ("8", "PYOBJECTHEADER_TYPE_TAG_OFFSET"):
            continue
        tag = ast.unparse(call.args[where])
        if tag.startswith("PY_TYPE_"):
            yield tag.removeprefix("PY_TYPE_")
        elif call.func.id == "pcc_gc_alloc" and ("PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET" in tag or tag in class_tags):
            yield "INSTANCE"


# ---- the comparison -------------------------------------------------------------

def slot_problems(sources):
    """Slots that the visitor and the deallocator do not agree about."""
    for layout in LAYOUTS:
        reported = Counter(counted(layout, sources))
        ended = ordinary_end(layout, sources)
        given_back = Counter(ended.released)
        for address,count in ended.temporary.items():
            if count:
                yield layout.type, f"{layout.name}: temporary owner {ended.label(address)} retained {count} times"
        for (type_name, label), targets in UNREPORTED_LEAF.items():
            if type_name == layout.type:
                assert given_back.pop(label, 0) == 1 and label not in reported, "UNREPORTED_LEAF is out of date"
                for target in LAYOUTS:
                    if target.type in targets:
                        assert counted(target, sources) == [], f"{target.name} is no leaf any more"
        for label in sorted(set(reported) - set(given_back)):
            yield layout.type, f"{layout.name}: the visitor reports {label}, which the release does not give back"
        for label in sorted(set(given_back) - set(reported)):
            yield layout.type, f"{layout.name}: the release gives back {label}, which the visitor does not report"
        for who, slots in (("the visitor reports", reported), ("the release gives back", given_back)):
            for label, times in slots.items():
                if times > 1:
                    yield layout.type, f"{layout.name}: {who} {label} {times} times"


def registration_problems(sources):
    """Owning objects that are not registered, and registered ones that own nothing."""
    owning = {layout.type for layout in LAYOUTS if counted(layout, sources)} | {DESCRIBED}
    sites = construction_sites(sources)
    for site in sites:
        if (site.file, site.function) in UNREGISTERED_ON_PURPOSE:
            continue
        if site.type in owning and not site.registered:
            yield site.type, f"{site.file}: {site.function} makes a {site.type} and does not register it"
        elif site.type not in owning and site.registered:
            yield site.type, f"{site.file}: {site.function} registers a {site.type}, which reports no reference"
    # An instance of a user class has the tag of its class.
    for missing in sorted(owning - {site.type for site in sites} - {"USER_CLASS_START"}):
        yield missing, f"no function makes a {missing}: construction_sites is out of date"


def registered_types(sources):
    types = {site.type for site in construction_sites(sources) if site.registered}
    return types | ({"USER_CLASS_START", "VALUEBOX"} if "INSTANCE" in types else set())


def disposal_problems(sources):
    """Registered types that the collector frees in another way than the last release does."""
    for type_name in sorted(registered_types(sources)):
        tag = getattr(abi, "PY_TYPE_" + type_name)
        if not disposed_by_collector(tag, sources):
            continue  # its hold goes back after the world runs, through the ordinary release
        ordinary = deallocator(tag, sources, "_dealloc_dispatch", tag)
        collected = deallocator(tag, sources, "_dealloc_unreachable")
        if ordinary != collected:
            yield type_name, f"{type_name}: the last release calls {ordinary}, the collector {collected}"


def emptied_problems(sources):
    """Deallocators that need a reference which the collector has already taken out."""
    registered = registered_types(sources)
    for layout in LAYOUTS:
        if layout.type not in registered or not disposed_by_collector(layout.tag, sources):
            continue
        ordinary, collected = (traces(end(layout, sources)) for end in (ordinary_end, collected_end))
        for who, more, less in (("the last release", ordinary, collected), ("the collector", collected, ordinary)):
            for what, difference in (("calls", more[0] - less[0]), ("leaves", more[1] - less[1])):
                if difference:
                    yield layout.type, f"{layout.name}: only {who} {what} {sorted(difference)}"


def problems(sources):
    return [*slot_problems(sources), *registration_problems(sources), *disposal_problems(sources),
            *emptied_problems(sources)]


# ---- tests ---------------------------------------------------------------------

@pytest.fixture(scope="module")
def current():
    return problems(Sources())


def test_every_tag_has_a_layout():
    tags = {name.removeprefix("PY_TYPE_") for name in vars(abi) if name.startswith("PY_TYPE_")}
    assert tags == TYPES | set(NO_LAYOUT) | {DESCRIBED}


def test_registration_visit_and_release_agree(current):
    assert [text for _, text in current] == []


def test_exceptions_name_functions_that_exist():
    made = {(site.file, site.function): site for site in construction_sites(Sources())}
    assert {key for key in UNREGISTERED_ON_PURPOSE if key not in made or made[key].registered} == set()
    # The reason that the table gives for py_tuple_new.
    setter = Sources().functions("py_tuple.py")["py_tuple_set_item"]
    assert "py_gc_track(tuple_ptr)" in ast.unparse(setter)


@pytest.mark.parametrize("file, old, new, expected", [
    pytest.param(
        "py_memoryview_runtime.py", "        py_gc_track(view)\n", "        pass\n",
        "_new makes a MEMORYVIEW and does not register it", id="constructor-forgets-to-register"),
    pytest.param(
        "py_iter.py", "    it = pcc_gc_alloc(48, PY_TYPE_ITER, 0)\n",
        "    return pcc_gc_alloc(48, PY_TYPE_ITER, 0)\n\n\ndef _rest(it, seq, source, kind):\n",
        "_iter_new_watching makes a ITER and does not register it", id="one-of-several-constructors-forgets"),
    pytest.param(
        "py_memoryview_runtime.py", "    return _publish(result)\n\n\ndef _bound(",
        "    return result\n\n\ndef _bound(",
        "_new makes a MEMORYVIEW and does not register it", id="one-caller-forgets-to-publish"),
    pytest.param(
        COLLECTOR, "                pcc_memoryview_gc_prepare_clear(obj)\n", "                pass\n",
        "MEMORYVIEW: only the last release leaves", id="export-count-kept-after-the-base-is-taken-out"),
    pytest.param(
        VISITOR, "        total = 5\n        family = 7\n", "        total = 4\n        family = 7\n",
        "FUNC: the release gives back 88, which the visitor does not report", id="visitor-forgets-a-slot"),
    pytest.param(
        VISITOR, "            slot_offset = 32 + cursor * 8\n", "            slot_offset = 32\n",
        "COROUTINE: the visitor reports 32 3 times", id="visitor-repeats-a-slot"),
    pytest.param(
        VISITOR, "        elif family == 18:\n            slot_offset = 24 + cursor * 8\n",
        "        elif family == 18:\n            slot_offset = 16 + cursor * 8\n",
        "THREAD: the visitor reports 16, which the release does not give back", id="visitor-reports-a-plain-word"),
    pytest.param(
        "py_exc_objects.py", "    if not ptr_is_null(head):\n        py_decref(head)\n", "",
        "EXC: the visitor reports 80, which the release does not give back", id="release-forgets-a-slot"),
    pytest.param(
        "py_coroutine.py", "        py_decref(waiter)\n    pcc_gc_free_object_memory(o)\n",
        "        py_decref(waiter)\n        py_decref(waiter)\n    pcc_gc_free_object_memory(o)\n",
        "TASK: the release gives back 32 2 times", id="release-repeats-a-slot"),
    pytest.param(
        COLLECTOR, '    elif tag == abi_constant("object.type.exc"):\n        py_dealloc_exc(obj)\n', "",
        "EXC: the last release calls ['py_dealloc_exc'], the collector ['py_dealloc_generic']",
        id="collector-has-no-branch"),
    pytest.param(
        "py_class.py", "    py_gc_track(inst)\n    # The freshly allocated instance", "    # The freshly allocated instance",
        "py_instance_new makes a INSTANCE and does not register it", id="instance-allocation-tag-not-registered"),
    pytest.param(
        "py_class.py", "    box = py_instance_new(cls)\n", "    box = null()\n",
        "py_valuebox_new makes a VALUEBOX and does not register it", id="retagging-wrapper-loses-registered-allocator"),
    pytest.param(
        "py_file.py", "    py_gc_track(out)\n", "",
        "_file_open_body makes a FILE and does not register it", id="an-opened-file-is-not-registered"),
    pytest.param(
        "py_file_layers.py", "    py_gc_track(out)\n", "",
        "_new_lower makes a FILE and does not register it", id="a-lower-file-is-not-registered"),
    # The collector would free the memory of a file, and neither write what is
    # buffered nor close the descriptor.
    pytest.param(
        COLLECTOR, '    elif tag == abi_constant("object.type.file"):\n        py_dealloc_file(obj)\n', "",
        "FILE: the last release calls ['py_dealloc_file'], the collector ['py_dealloc_generic']",
        id="collector-frees-a-file-without-its-deallocator"),
    # Closed after its slots are empty, the upper file closes the stream, and
    # the lower one keeps it and is not marked closed: its own end would close
    # the stream again.
    pytest.param(
        "py_file.py", "        _file_close(lower, report)\n        py_decref(lower)\n",
        "        _file_close(lower, report)\n",
        "FILE (text over its buffer): the visitor reports 56, which the release does not give back", id="file-temporary-retain-not-released"),
    pytest.param(
        "py_dunder.py", "        return py_file_finalize_pending(o)\n", "        return 0\n",
        "FILE (text over its buffer): only the collector leaves ['56+16 = 16'", id="a-file-is-closed-too-late"),
])
def test_a_forgotten_place_is_reported(tmp_path, file, old, new, expected):
    found = [text for _, text in problems(Sources(tmp_path, [(file, old, new)]))]
    assert any(expected in text for text in found), found
