"""Source overlays for the opt-in allocation diagnostic only.

The overlays are not tied to one version of the sources. An edit whose anchor
moved raises here. An allocation the overlay does not observe leaves the
counters unbalanced, or unequal to the allocator's own count, and the exporter
then writes no complete report.
"""
import ast,hashlib
from pathlib import Path
OWNERS=('pcc/runtime/py/py_obj.py','pcc/runtime/py/py_class_create.py','pcc/runtime/py/py_tuple.py','pcc/runtime/py/py_str.py','pcc/runtime/py/freestanding_c_linux_start.py','pcc/runtime/py/freestanding_allocator.py')
def blob(raw:bytes)->str:return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def exact(s,a,b,n=1):
    if s.count(a)!=n:raise ValueError(f'anchor {a!r} expected {n}, got {s.count(a)}')
    return s.replace(a,b)
def fnrange(s,name):
    t=ast.parse(s); nodes=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise ValueError(name)
    lines=s.splitlines(keepends=True);n=nodes[0];return sum(map(len,lines[:n.lineno-1])),sum(map(len,lines[:n.end_lineno]))
def edit_fn(s,name,edit):
    a,b=fnrange(s,name);return s[:a]+edit(s[a:b])+s[b:]
def ordinary(s):
    gate='    if size < 16 or type_tag == PY_TYPE_DESCRIBED_LAYOUT:\n        return null()'
    s=exact(s,gate,gate.replace('        return null()','        pcc_perf_alloc_reject(0)\n        return null()')+'\n    receipt: i64 = i64(pcc_perf_alloc_begin(type_tag, size))')
    # A failed speculative lone-cell lookup is NOT an allocation failure.
    # It falls through to the same receipt at the normal allocator. A
    # successful fast return must count both managed and physical route.
    fast='        fresh = pcc_allocator_alloc_live_alone(size, type_tag, flags)\n        if ptr_is_null(fresh) == 0:\n            return fresh'
    s=exact(s,fast,fast.replace('            return fresh','            pcc_perf_alloc_route_note_pointer(size, fresh)\n            pcc_perf_alloc_end(receipt, size, 1)\n            if type_tag == PY_TYPE_STR:\n                pcc_perf_string_note(0, i64(load_i64(frame_address(), 8)), size)\n            return fresh'))
    s=exact(s,'    if ptr_is_null(obj) != 0:\n        return obj','    if ptr_is_null(obj) != 0:\n        pcc_perf_alloc_end(receipt, size, 0)\n        return obj')
    s=exact(s,'    if published < 0:\n        return null()','    if published < 0:\n        pcc_perf_alloc_end(receipt, size, 0)\n        return null()')
    s=exact(s,'        if pcc_gc_pointer_register(obj) < 0:\n            return null()','        if pcc_gc_pointer_register(obj) < 0:\n            pcc_perf_alloc_end(receipt, size, 0)\n            return null()')
    # Match the final physical return, never a nested return substring.
    lines=s.splitlines(keepends=True)
    if lines[-1] != '    return obj\n':raise ValueError('ordinary final return')
    lines.insert(-1,'    pcc_perf_alloc_end(receipt, size, 1)\n    if type_tag == PY_TYPE_STR:\n        pcc_perf_string_note(0, i64(load_i64(frame_address(), 8)), size)\n')
    return ''.join(lines)
def described(s):
    # Three validation rejections before any accounting or no-park.
    for cond in ('if ptr_is_null(output) != 0 or ptr_is_null(load_ptr(output,0)) == 0:', 'if size < 32:', 'if reference_count < 0:'):
        s=exact(s,'    '+cond+'\n        return 0','    '+cond+'\n        pcc_perf_alloc_reject(1)\n        return 0')
    s=exact(s,'    pcc_gc_note_alloc(size)','    receipt: i64 = i64(pcc_perf_alloc_begin(PY_TYPE_DESCRIBED_LAYOUT, size))\n    pcc_gc_note_alloc(size)')
    s=exact(s,'    if ptr_is_null(obj) != 0:\n        return 0','    if ptr_is_null(obj) != 0:\n        pcc_perf_alloc_end(receipt, size, 0)\n        return 0')
    for anchor in ('        free(obj)  # private, no managed root or tag visible','                free(obj)  # unexpected private raw mapping, not registered','            free(obj)  # insertion failed, no exact key or root was published'):
        indent=anchor[:len(anchor)-len(anchor.lstrip())];s=exact(s,anchor+'\n'+indent+'return 0',anchor+'\n'+indent+'pcc_perf_alloc_end(receipt, size, 0)\n'+indent+'return 0')
    s=exact(s,'    return 1\n','    pcc_perf_alloc_end(receipt, size, 1)\n    return 1\n')
    return s
def edit_obj(s):
    s=exact(s,'from pcc.unsafe import (\n    cstr,','from pcc.unsafe import (\n    frame_address,\n    cstr,')
    anchor='py_dealloc_int = extern("py_dealloc_int", (c_ptr,), c_void)'
    s=exact(s,anchor,'pcc_perf_alloc_begin = extern("pcc_perf_alloc_begin", (c_int32, c_int64), c_int64)\npcc_perf_alloc_end = extern("pcc_perf_alloc_end", (c_int64, c_int64, c_int32), c_void)\npcc_perf_alloc_reject = extern("pcc_perf_alloc_reject", (c_int32,), c_void)\npcc_perf_string_note = extern("pcc_perf_string_note", (c_int32, c_int64, c_int64), c_void)\npcc_perf_alloc_route_note_pointer = extern("pcc_perf_alloc_route_note_pointer", (c_int64, c_ptr), c_void)\n\n'+anchor)
    return edit_fn(edit_fn(s,'pcc_gc_alloc',ordinary),'pcc_gc_described_alloc_into_root',described)
def edit_class(s):
    anchor='def _class_construct_finish(roots, borrowed, success: int):'
    s=exact(s,anchor,'pcc_perf_alloc_class_bind = extern("pcc_perf_alloc_class_bind", (c_int32, c_ptr), c_void)\n\n\n'+anchor)
    def edit(f):return exact(f,'        result = pcc_gc_load_ptr(null(), roots)','        result = pcc_gc_load_ptr(null(), roots)\n        pcc_perf_alloc_class_bind(load_i32(result, PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET), load_ptr(result, PYCLASSOBJECT_NAME_OFFSET))')
    return edit_fn(s,'_class_construct_finish',edit)

def edit_tuple(s):
    s=exact(s,'from pcc.unsafe import (\n    cstr,','from pcc.unsafe import (\n    frame_address,\n    cstr,')
    marker='@c_abi_export("py_tuple_new")'
    s=exact(s,marker,'pcc_perf_tuple_note = extern("pcc_perf_tuple_note", (c_int64, c_int64, c_int32), c_void)\npcc_perf_tuple_owned_root_note = extern("pcc_perf_tuple_owned_root_note", (c_int64, c_int64, c_int32), c_void)\n\n\n'+marker)
    def new_tuple(f):
        a='    bytes_total: int = PYTUPLEOBJECT_SIZE + n * 8';f=exact(f,a,'    caller_pc: i64 = i64(load_i64(frame_address(), 8))\n'+a)
        a='    if ptr_is_null(t):\n        if py_err_occurred() == 0:\n            py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))';f=exact(f,a,'    if ptr_is_null(t):\n        pcc_perf_tuple_note(caller_pc, n, 0)\n        if py_err_occurred() == 0:\n            py_raise_owned(py_exc_new(19, cstr("tuple: out of memory")))')
        # The allocator already clears tuple items. Observe the actual final
        # initialized length and retain the exact success-return anchor.
        a='    store_i64(t, PYTUPLEOBJECT_LEN_OFFSET, n)             # len = n\n    return t'
        return exact(f,a,a.replace('    return t','    pcc_perf_tuple_note(caller_pc, n, 1)\n    return t'))
    s=edit_fn(s,'py_tuple_new',new_tuple)
    def owned_root(f):
        anchor='    store_ptr(output, 0, py_tuple_new(count))'
        f=exact(f,anchor,'    parent_pc: i64 = i64(load_i64(frame_address(), 8))\n'+anchor)
        anchor='    if ptr_is_null(load_ptr(output, 0)) != 0:\n        return _tuple_owned_construction_failed(output)'
        f=exact(f,anchor,'    if ptr_is_null(load_ptr(output, 0)) != 0:\n        pcc_perf_tuple_owned_root_note(parent_pc, count, 0)\n        return _tuple_owned_construction_failed(output)\n    pcc_perf_tuple_owned_root_note(parent_pc, count, 1)')
        return f
    return edit_fn(s,'py_tuple_from_owned_roots',owned_root)

def edit_string(s):
    s=exact(s,'from pcc.extern import extern, c_abi_export, c_int32, c_int64, c_ptr','from pcc.extern import extern, c_abi_export, c_int32, c_int64, c_ptr, c_void')
    s=exact(s,'from pcc.unsafe import (\n    memmove,','from pcc.unsafe import (\n    frame_address,\n    load_i64,\n    memmove,')
    marker='@c_abi_export("py_str_new")'
    s=exact(s,marker,'pcc_perf_string_note = extern("pcc_perf_string_note", (c_int32, c_int64, c_int64), c_void)\n\n\n'+marker)
    # The public wrappers now share one allocating implementation. Observe
    # only successful allocations, not the shared empty/ASCII image return.
    # Keep the frame address at the public entry so the caller is attributed.
    def edit(f, call):
        return exact(f, '    return '+call+'\n',
                     '    s = '+call+'\n'
                     '    if ptr_is_null(s) == 0:\n'
                     '        pcc_perf_string_note(1, load_i64(frame_address(), 8), PYSTROBJECT_SIZE + byte_len + 1)\n'
                     '    return s\n')
    s=edit_fn(s,'py_str_new',lambda f:edit(f,'_str_new(utf8, byte_len, -1)'))
    return edit_fn(s,'py_str_new_ascii',lambda f:edit(f,'_str_new(data, byte_len, byte_len)'))

def overlay_source(relative, raw):
    if relative not in OWNERS:raise ValueError('not an allocation diagnostic source: '+relative)
    s=raw.decode('utf8')
    if relative.endswith('py_obj.py'):v=edit_obj(s)
    elif relative.endswith('py_class_create.py'):v=edit_class(s)
    elif relative.endswith('py_tuple.py'):v=edit_tuple(s)
    elif relative.endswith('py_str.py'):v=edit_string(s)
    else:v=s # Allocator and _start use exact IR diagnostic overlays.
    ast.parse(v);return v.encode('utf8')
