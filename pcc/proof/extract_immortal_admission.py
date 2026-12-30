"""Bind immortalization, flag-only CAS admission, and shard ownership.

The projection is the logical TRACKED/count transition of a stable object.
Actual address ownership, caller's live reference, raw-thread registration,
mode-transition and shard locks retain their existing proof obligations.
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
    'freestanding_gc_tracking.py': {
        '_track_flags_if_mortal': '3e53b04bfb03b276c3632aae762476b649ded09bb56424a7fdcbdd36737d00d5',
        'py_gc_track': 'b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159',
        'py_gc_untrack': '7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae',
        '_tracked_count_note': '824f18c11b90fffb9998d088c7836b1f3d0ba659694268af3130ad1199ba797f',
        '_flag_only_tracking': '6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5',
        '_tracked_shard_lock': '28e80681e055e41cb4fdd8b2eb00261361ef426d998b29e159985863dc53771d',
        '_tracked_shard_unlock': '6c767d965814b2556cfe9d2cdfbd9dee22e4c4c82deb86cba27ee25070240842',
    },
    'py_obj.py': {'pcc_gc_immortalize': '883722fff051f7823d09f906a2c4ddf8b76a039576a31e959ae9b0942930615a'},
    'freestanding_thread_kernel_pthread.py': {
        'pcc_thread_no_park_enter': '35e9605db76669de6f1a20fada2775786e8a4e54518df79cfec95ed9a1600224',
        'pcc_thread_no_park_exit': 'd1b5eb6257b065d59f893de953cb1b0767921280aaa932223a05f2f68dfad6c3',
        'pcc_thread_safepoint': 'e61cf07bfc899ece9ccfb69790cf79bfff1c3dfcceae0134e33945931f8bcff2',
    },
    'py_capi_object_runtime.py': {
        'PyObject_GC_Track': '949be4a27d8a5731530a5964ed8311ef1aaa1d4848534ec4eb0d1f923a97ed8d',
        '_Py_SetImmortal': '9577141bef9a49697fb077b49d27e3059f09058deb8d18dd8088537540d46004',
    },
    'py_tuple.py': {'py_tuple_set_item': 'e6b5e8fce6769de618ab4c1cab940e97390c66a2d24b2afda169bfc91cf7a491'},
}


def translate(root=ROOT):
    trees = {}
    for file, pins in PINS.items():
        tree = trees[file] = ast.parse((Path(root)/file).read_text())
        bindings = {n: ('function', n) for n in pins}
        primitives = {'atomic_load_i32', 'atomic_rmw_i32', 'atomic_cas_i32'}
        used = {n.id for name in pins for n in ast.walk(function(tree, name))
                if isinstance(n, ast.Name) and n.id in primitives}
        validate_bindings(tree, {**bindings, **{n: ('pcc.unsafe', n) for n in used}})
        for name, digest in pins.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
                raise ValueError('unsupported immortal admission source: '+name)
    track = trees['freestanding_gc_tracking.py']
    for name, value in {'_IMMORTAL': 1, '_TRACKED': 2}.items():
        expected = normalized(ast.parse(f'{name}: i64 = {value}').body[0])
        if sum(normalized(s) == expected for s in track.body) != 1:
            raise ValueError('unexpected tracking mask '+name)
    obj = trees['py_obj.py']
    constants = {'PYOBJECTHEADER_FLAGS_OFFSET': 12, 'PY_FLAG_IMMORTAL': 1, 'PY_FLAG_GC_TRACKED': 2}
    validate_bindings(obj, {n: ('pcc.runtime.py.py_abi_constants', n) for n in constants})
    abi = ast.parse((Path(root)/'py_abi_constants.py').read_text())
    for name, value in constants.items():
        expected = normalized(ast.parse(f'{name} = {value}').body[0])
        if sum(normalized(s) == expected for s in abi.body) != 1:
            raise ValueError('unexpected header ABI '+name)
    for file, bindings in {
        'py_obj.py': {'pcc_thread_no_park_enter': '()', 'pcc_thread_no_park_exit': '()',
                      'py_gc_untrack': '(c_ptr,)'},
        'py_capi_object_runtime.py': {'py_gc_track': '(c_ptr,)', 'pcc_gc_immortalize': '(c_ptr,)'},
        'py_tuple.py': {'py_gc_track': '(c_ptr,)'},
    }.items():
        for n, args in bindings.items():
            exp = normalized(ast.parse(f'{n} = extern("{n}", {args}, c_void)').body[0])
            if sum(normalized(s) == exp for s in trees[file].body) != 1:
                raise ValueError('unexpected admission ABI binding '+n)
    return '''"""Actual conditional TRACKED publication and the immortalization cut.

The two header bits are projected exactly; other_equal represents equality
of the remaining header bits at the strong CAS. A failed attempt does not
write or own a count delta. The node path serializes table publication and
removal by the same shard. The setting of IMMORTAL and completed untrack
occur before no-park exit, so an exact stopped view cannot observe the
intermediate state. Existing concurrent view identity checks and a valid
live caller owner are premises; this is not an entire object-graph proof.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat

class Flags(Data):
    pass

@dataclass(frozen=True)
class F(Flags):
    immortal: Bool
    tracked: Bool

class Attempt(Data):
    pass

@dataclass(frozen=True)
class A(Attempt):
    flags: Flags
    credit: Bool
    retry: Bool

# The previous word of the successful CAS says whether this caller owns
# the tracked-count increment. An already immortal observation writes none.
def compare_track(seen: Flags, current: Flags, other_equal: Bool) -> Attempt:
    match seen:
        case F(i,t):
            match current:
                case F(j,u):
                    if i:
                        return A(current,False,False)
                    if j or (t and not u) or (u and not t) or not other_equal:
                        return A(current,False,True)
                    return A(F(False,True),not t,False)

# The node-mode guard under the shard lock rejects existing membership or
# immortality; an overlapping publication before the flag is set is removed
# by the later untrack under that same shard.
def node_track(current: Flags) -> Attempt:
    match current:
        case F(i,t):
            return A(current,False,False) if i or t else A(F(False,True),True,False)

def immortal(current: Flags) -> Flags:
    match current:
        case F(i,t):
            return F(True,t)

def untrack(current: Flags) -> Flags:
    match current:
        case F(i,t):
            return F(i,False)

def tracked_debit(current: Flags) -> Bool:
    match current:
        case F(i,t):
            return t

def complete_immortal(current: Flags) -> Flags:
    return untrack(immortal(current))

# This is the first test in pcc_thread_safepoint, on the no-park depth.
# The registered running mutator does not report itself parked here.
def poll_suppressed(depth: Nat) -> Bool:
    return 0 < depth
'''

if __name__ == '__main__':
    sys.stdout.write(translate())
