"""Bind the successful positive-length native binary FILE read to its root window.

The projection covers the path that reaches fread, not all read branches.
Source pins are on the actual functions and the root/blocked-state entry
points; the slot offsets and frame lengths are separately extracted.
A successful retain is interpreted by the existing counted-root/roster
proofs. Registration may be disabled or fail: the counted owner theorem
covers that case only when the runtime counts the retained owner.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
PINS = {
'py_file.py': {
    'py_file_read': '1983b60f4ba51a01d430d8af226915f3486085bbdd118a513a0155207351a282',
    '_file_guarded': '4cc2e2cfbc938905ed75e01164fd44f06549e5f26568deca4cb4d01a26212096',
    '_file_drop': 'e552cd4967e03c8f3eb0b0e077f21c8f71ce4cbefb9a1a986b13f792f933e6a6',
    '_file_adopt': '0d55f9d780f83fe3f4e6d27a31618a7757aeafbe0c93e69501aefa7e3b2d3ebb',
    '_file_read_body': '6a0dcb15087388e958652e9237b5f87e2d3796d713cdbe88f42ca27575ecda0a',
    '_file_binary_read': 'e781ba080ca7aa180610b677e653e82ca07ab61e26e261b6d2b5d83b9cbf5809',
    '_file_receive': '352b2c8a26a471be9355404c7d751bc83366665a7e79e37e5948d8d23755420e',
    '_file_receive_direct': '1ad5417130d593a5b9401f23d68d67e99e395b82619e2a898eac2fe53f7f4c09', '_file_interrupted': '50fe312f7eda03e47e5544e3b4b280dc7798c7ad9fac08c23983dd06a97ea6e0',
    '_file_fill': '0cfeed7e62a0e76ca693c8522c8be87f9024835504a94b77747c0e9ed256e131',
    '_file_source': 'db8be898d82b53c0b5ab1938fd0e547131b755c3c1ec2e6503f5b42a7a0e2843',
    '_file_lower': 'a003180b16c81d7c1585ff67f81ae6c9363f212765d35cb183792dc219442037',
    '_stream_read': '014dfb231f1fca8761229d75aceee5e4da18065d3adddb3db2d1c1a46b400dae',
    '_file_open_for': '0f8ab29786765bc07aeef4503afd778fd2cdbdc57007d3d830ff1e2637a678a8',
},
'py_obj.py': {
    'pcc_gc_root_copy_borrowed': '73ee546ad2d68f0159bee638b50c8095f347aa25e8b957da626f7fcd554b8a13',
    '_gc_root_copy_local_locked': 'd3764993261ad8480ab1aabe07e336890fc2c8969b091de2ef7abfe70ab69bda',
    'pcc_gc_frame_enter': '2dfe8f4f4caf1a34044d20609373eee7c454c71fe4137d8fbf6f1c342eca377d',
    'pcc_gc_frame_leave': 'd6921bda7521951e7b21d37afc648f2954687fca67ee3db0e415c5ad77d7a629',
},
'py_print_sys.py': {
    'pcc_file_blocking_leave': '02fcb3259dbceb6ec86208105b91af6d2b69d767bf712aaa1018acea2cfa44c8',
},
'freestanding_thread_kernel_pthread.py': {
    'pcc_thread_blocking_enter': '15a109882e6038175c695ecde6300313d0c203cb03b6a6bdde50876ba5723720',
    '_enter_exited': '90b8830e011996471a07a62f66b021811daf1760f546267d3770038bd4b1eae2',
    '_thread_record_mark': 'f34b8a2071e0149ce76672e8664a14d22128e82587bdac401204a74c7541700c',
    '_thread_snapshot_roots': 'e1d756502d13c823e42ec045fed8f697e77ccd95152fcdc5d78ed183f446698a',
    'pcc_thread_blocking_leave': '491239b4cf4bf704779227f889d83a3084609b138221838fffb06756e6651eb1',
    '_leave_exited': '84abc24cdbff8314e2142470f62463e34217d0c93bf6a4e578411b3310500fe9',
},
'freestanding_gc_frame_registry.py': {
    'pcc_gc_note_frame_enter': 'aa2e338d21e82e76bdb2af540b23a4699842a2cbb0efe6bb00d05ca44c400007',
    'pcc_gc_note_frame_leave': '9501e5e554c18b9c6df1858338bab9fe50e0a671efff8cbe68aa25b1247b9024',
},
'freestanding_gc_cycle_collector.py': {
    '_mark_runtime_roots': '3dce35de876a033a5fffb65d7cebb44640a732bcb783157f31c6c0042fce2c6c',
    '_maybe_finalize_unreachable': '3a24ea252400a56b9d9f2218a267898e02cfcb0dce30a1482d1331674f6c7851',
},
}

def translate(root=ROOT):
    trees = {}
    for file, pins in PINS.items():
        tree = trees[file] = ast.parse((Path(root) / file).read_text())
        validate_bindings(tree, {name: ('function', name) for name in pins})
        for name, digest in pins.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
                raise ValueError('unsupported FILE read/root window: ' + name)

    file = trees['py_file.py']
    def integer(name):
        matches = [node.value for node in file.body
                   if isinstance(node, ast.Assign) and len(node.targets) == 1
                   and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name]
        if len(matches) != 1 or not isinstance(matches[0], ast.Constant) or type(matches[0].value) != int:
            raise ValueError('unsupported FILE frame layout: ' + name)
        return matches[0].value
    first = integer('_FILE_FIRST')
    word = integer('_FILE_BYTES')
    count = integer('_FILE_COUNT')
    last = integer('_FILE_TEMP')
    for expected in ('define_global_i32("pcc_file_borrowed_map", -5)',
                     'define_global_i32("pcc_file_owned_map", _FILE_COUNT)'):
        if sum(normalized(node) == normalized(ast.parse(expected).body[0]) for node in file.body) != 1:
            raise ValueError('changed FILE frame map')
    for name, args, result in (
        ('pcc_gc_frame_enter', '(c_ptr,c_ptr)', 'c_void'),
        ('pcc_gc_frame_leave', '(c_ptr,)', 'c_void'),
        ('pcc_gc_root_copy_borrowed', '(c_ptr,c_ptr)', 'c_int64'),
        ('pcc_thread_blocking_enter', '(c_ptr,)', 'c_int64'),
        ('pcc_file_blocking_leave', '(c_int64,)', 'c_void'),
    ):
        wanted = normalized(ast.parse(f'{name} = extern("{name}", {args}, {result})').body[0])
        if sum(normalized(node) == wanted for node in file.body) != 1:
            raise ValueError('changed FILE root/blocking ABI ' + name)
    guard = function(file, '_file_guarded')
    body = guard.body
    calls = [(node.lineno, ast.unparse(node)) for node in ast.walk(guard) if isinstance(node, ast.Call)]
    def position(prefix):
        rows = [line for line, expr in calls if expr.startswith(prefix)]
        if len(rows) != 1:
            raise ValueError('changed FILE lifecycle: ' + prefix)
        return rows[0]
    positions = [
        position("pcc_gc_frame_enter(global_addr('pcc_file_borrowed_map'), borrowed)"),
        position("pcc_gc_frame_enter(global_addr('pcc_file_owned_map'), slots)"),
        position('pcc_gc_root_copy_borrowed('),
        position('_file_read_body('),
        position('_file_drop(slots, index)'),
        position('pcc_gc_frame_leave(slots)'),
        position('pcc_gc_frame_leave(borrowed)'),
    ]
    if positions != sorted(set(positions)):
        raise ValueError('changed FILE root lifetime order')
    read = function(file, '_stream_read')
    read_calls = [ast.unparse(n) for n in ast.walk(read) if isinstance(n, ast.Call)]
    if [s for s in read_calls if s.startswith(('pcc_thread_blocking_enter(', 'fread(', 'pcc_file_blocking_leave('))] != [
            'pcc_thread_blocking_enter(frame_address())', 'fread(target, 1, count, fp)', 'pcc_file_blocking_leave(entered)']:
        raise ValueError('changed FILE blocking interval')
    return f'''"""Source-derived layout for the owned native FILE read root window.

The positive-length binary path reaching fread has the borrowed and owned
frame linked (if enabled and registration succeeds), successful first-slot
copy, and the wait bracket entirely before cleanup. Cleanup drops the
owned inputs and then leaves both maps. The count-based theorem also applies
when the registry is disabled if the retained reference is counted.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat

def first_slot() -> Nat:
    return {first}

def slot_bytes() -> Nat:
    return {word}

def owned_slots() -> Nat:
    return {count}

def borrowed_slots() -> Nat:
    return 5

def cleanup_start() -> Nat:
    return {last}
'''

if __name__ == '__main__':
    sys.stdout.write(translate())
