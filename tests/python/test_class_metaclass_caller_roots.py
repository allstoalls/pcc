"""The actual compiler caller supplies live registered owners.

The one collector never moves an object, so the owners take no address
lease (22d737106).
"""
from collections import deque
import re

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module


def test_metaclass_setter_uses_registered_live_sources():
    module = infer_module(parse_and_lift('''class Meta(type):
    pass
class Example(metaclass=Meta):
    value = ('kept',)
''', 'metaclass_owners.py', 'metaclass_owners'))
    codegen = L1CodeGen(module, ir_scaffold_mode='on')
    codegen._prefer_native_callable_values = True
    text = str(codegen.generate(module))
    selected = [body for body in re.findall(r'^define [^\n]*\{\n.*?^}', text, re.M | re.S)
                if re.search(r'\bcall [^\n]*@py_class_set_metaclass\(', body)]
    assert selected
    for body in selected:
        assert not re.search(
            r'@(?:pcc_gc_(?:foreign|borrowed)_lease_(?:acquire|release)'
            r'|pcc_gc_root_copy(?:_borrowed)?_lease)\(', body)
        aliases = dict(re.findall(r'(%[-\w.]+) = bitcast ptr (%[-\w.]+) to ptr', body))

        def physical(value):
            seen = set()
            while value in aliases:
                assert value not in seen
                seen.add(value)
                value = aliases[value]
            return value

        loaded = dict(re.findall(r'(%[-\w.]+) = load ptr, ptr (%[-\w.]+)', body))
        setters = re.findall(r'@py_class_set_metaclass\(ptr (%[-\w.]+), ptr (%[-\w.]+)\)', body)
        required = {physical(loaded[value]) for arguments in setters for value in arguments}
        assert len(required) >= 2
        blocks = {}
        current = None
        for line in body.splitlines()[1:-1]:
            label = re.match(r'^([-\w.$]+):', line)
            if label:
                current = label.group(1)
                blocks[current] = []
            elif current is not None:
                blocks[current].append(line.strip())
        queue = deque([(next(iter(blocks)), frozenset(), frozenset())])
        visited = set()
        calls = 0
        while queue:
            state = queue.popleft()
            if state in visited:
                continue
            visited.add(state)
            block, live, registered = state
            live, registered = set(live), set(registered)
            successors = []
            for line in blocks[block]:
                # Frames register through the plain or the mapped entries,
                # thread-local for a private frame (c0f47b91).
                enter = re.search(r'@pcc_gc_frame_enter(?:_lifo)?(?:_local)?(?:_mapped)?\(ptr [^,]+, ptr (%[-\w.]+)\)', line)
                if enter:
                    registered.add(physical(enter.group(1)))
                store = re.search(r'store ptr (null|%[-\w.]+), ptr (%[-\w.]+)', line)
                if store and physical(store.group(2)) in required:
                    root = physical(store.group(2))
                    live.discard(root) if store.group(1) == 'null' else live.add(root)
                publication = re.search(r'@pcc_gc_store_root\(ptr (%[-\w.]+), ptr (null|%[-\w.]+)\)', line)
                if publication and physical(publication.group(1)) in required:
                    root = physical(publication.group(1))
                    live.discard(root) if publication.group(2) == 'null' else live.add(root)
                setter = re.search(r'@py_class_set_metaclass\(ptr (%[-\w.]+), ptr (%[-\w.]+)\)', line)
                if setter:
                    for value in setter.groups():
                        root = physical(loaded[value])
                        assert root in live and root in registered, (block, root, live, registered)
                    calls += 1
                leave = re.search(r'@pcc_gc_frame_leave(?:_lifo)?(?:_mapped)?\(ptr (%[-\w.]+)\)', line)
                if leave:
                    registered.discard(physical(leave.group(1)))
                # The one collector's root copy retains an owner into the
                # empty destination root and takes no lease.
                copy = re.search(r'@pcc_gc_root_copy\(ptr (%[-\w.]+), ptr [^\n]*\)', line)
                if copy and physical(copy.group(1)) in required:
                    live.add(physical(copy.group(1)))
                if line.startswith(('br ', 'switch ')):
                    successors.extend(re.findall(r'label %([-\w.$]+)', line))
            queue.extend((label, frozenset(live), frozenset(registered)) for label in successors)
        assert calls
