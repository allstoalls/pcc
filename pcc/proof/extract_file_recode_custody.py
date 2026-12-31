"""Bind the FILE recode custody projection to the real native and linked maker.

The private linked maker is assumed to be the project's _recode_text, not
an application replacement for that private function. The arbitrary user
codec callbacks run before conditional publication under the graph lease.
The translated sequence omits actual callback effects on unrelated objects
and explicit concurrent I/O/decoder borrowers.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(__file__).resolve().parents[1]
PINS = {
'runtime/py/py_file_layers.py': {
    '_reconfigure': '41557de0f0fa9ffd3881b260c234b39cb0a86054f50619f80e2ab84db6439d47',
    '_use_library_text': '0ed0d62c440f05483e324edfe7a507701b29f2511e09c08ef942f92a54b41734',
    '_detach': '011aef31d5ee7a44ef34f60996a05daeeb392570dbedeb81500052bdc0147311',
    '_native_layer_open_locked': '6f50dd902763eb97a9bc6e8bb75de99956d56c4770291bdae02ecc514d88e23b',
    'pcc_file_layer': '0fca2f97496cf41e795b92e1f90644b6f314de778a68cc40b10643e05bb0110b',
    '_lower_slot': '2934f2817befbef1449ec3c2e45cdce86eab53bd48dbdb67a34d2a9a61c0d8f1',
    '_give': '8bf38e5591b2c705d1d9f490e4d70b4922c7ac42430bb20034bf19a6a7e332e7',
},
'runtime/py/py_file.py': {
    '_file_close': '854e9cbf7d763c04b0b180f883e4e9c2ce4b3d9b1bd80c0455b41befbd59a5f5',
    '_file_foreign': '2571fe37ca4ef22fc08dabdd4da46986849e88e375416ea9f99eb32e1f68e177',
    '_file_foreign_call': '646f97e23c903216d786d28121165bf4e51ca59be53cd2da8a7e66439dab3216',
    '_file_clear_decoder': '7e28148153471a650fdd76ab1c2bc63aa90a927fa3fd6f95ceb926429ee2a5d3',
    'py_file_finalize': '2ae498678ae12958ed8177ef81d8151ac272c3d9ff7928d3d099c6feaff76081',
    'py_file_finalize_pending': 'dc9b0fbe76e8d7880adc9680f5a7a016f29a76fda384d9298976ea48e13258c5',
},
'runtime/py/py_obj.py': {
    'pcc_gc_store_ptr': '6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b',
    'py_incref': '2535c166a24d6df7ec18d36498a689a9aa0f26f2b647ef7b6bd2e130d30e2842',
    'py_decref': '51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91',
},
'stdlib/_io.py': {
    '_recode_text': '4ed2a384d026e08eff09d2a3dc7b4276adc75898eaac2b45c4b01b7872a2d9ae',
    'TextIOWrapper.__init__': '6f517e5434f0557cf8c4f9586e720e212923900a879ce1a14322246c7a71f1fe',
    'TextIOWrapper.__del__': '171693e302d64cba998a1cc23d3cf6322ef76a947867c6b088cfebe76fe0519d',
    'TextIOWrapper.close': '242a585c9162a0fc5425116872874213a4b15124b381eaead53b778d1cc42a39',
    '_IOBase.__del__': '9e8093e2421c156a00ba80156a05db0b30bebf0393320e90cc914700ba21b69b',
    '_IOBase._finalize_close': 'dc836fc911eaa2c8720217117e2a83b6678ed3e1ef56a60a0aa3a48e70107ed2',
},
}

def translate(root=ROOT):
    for file, pins in PINS.items():
        tree = ast.parse((Path(root) / file).read_text())
        # Methods have a separate class scope; inputs in that scope are pinned
        # as whole functions and each enclosing class is identified uniquely.
        validate_bindings(tree, {name: ('function', name) for name in pins if '.' not in name})
        for name, digest in pins.items():
            scope = tree
            method = name
            if '.' in name:
                cls, method = name.split('.')
                classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == cls]
                if len(classes) != 1:
                    raise ValueError('unsupported FILE recode class: ' + cls)
                scope = classes[0]
            if hashlib.sha256(normalized(function(scope, method)).encode()).hexdigest() != digest:
                raise ValueError('unsupported FILE recode custody: ' + name)
        if file == 'stdlib/_io.py':
            text = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'TextIOWrapper'][0]
            field = normalized(ast.parse('_native_close_owner = False').body[0])
            if sum(normalized(s) == field for s in text.body) != 1:
                raise ValueError('changed ordinary text wrapper close ownership')
    return r'''
"""Projection of native-to-library FILE custody. The private maker constructs
a wrapper whose destructor does not close the borrowed lower; only the parent
can claim retirement. The graph transaction validates metadata, stream and
lower identity and current native open-chain admission before replacement.
The old lower has a local counted owner until after the transaction.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Nat, Data

class Route(Data): pass
@dataclass(frozen=True)
class Native(Route): pass
@dataclass(frozen=True)
class Library(Route): pass
@dataclass(frozen=True)
class Detached(Route): pass
@dataclass(frozen=True)
class Closed(Route): pass

class Right(Data): pass
@dataclass(frozen=True)
class Live(Right): pass
@dataclass(frozen=True)
class Pending(Right): pass
@dataclass(frozen=True)
class Spent(Right): pass
@dataclass(frozen=True)
class Standard(Right): pass

class State(Data): pass
@dataclass(frozen=True)
class S(State):
    route: Route
    lower: Nat
    stream: Nat
    metadata: Nat
    chain_open: Bool
    right: Right
    completions: Nat

class Snapshot(Data): pass
@dataclass(frozen=True)
class Saved(Snapshot):
    lower: Nat
    stream: Nat
    metadata: Nat

def matches(s:State,e:Snapshot)->Bool:
    match s.route:
        case Native():
            return s.chain_open and s.lower == e.lower and s.stream == e.stream and s.metadata == e.metadata
        case _: return False

def publish(s:State,e:Snapshot,wrapper:Nat,metadata:Nat)->State:
    if matches(s,e):
        return S(Library(),wrapper,0,metadata,s.chain_open,s.right,s.completions)
    return s

def discard(s:State)->State:
    return s

def detach(s:State)->State:
    match s.route:
        case Native():
            if s.chain_open:
                return S(Detached(),0,0,s.metadata,s.chain_open,s.right,s.completions)
            return s
        case _: return s

def claim_right(r:Right)->Right:
    match r:
        case Live(): return Pending()
        case _: return r

def close(s:State)->State:
    match s.route:
        case Native(): return S(Closed(),s.lower,0,s.metadata,False,claim_right(s.right),s.completions)
        case Library(): return S(Closed(),s.lower,0,s.metadata,False,claim_right(s.right),s.completions)
        case _: return s

def retire(s:State)->State:
    match s.right:
        case Pending():
            return S(s.route,s.lower,s.stream,s.metadata,s.chain_open,Spent(),s.completions+1)
        case _: return s

def outstanding(r:Right)->Nat:
    match r:
        case Live(): return 1
        case Pending(): return 1
        case _: return 0

def total(s:State)->Nat:
    return s.completions+outstanding(s.right)

class Move(Data): pass
@dataclass(frozen=True)
class Publish(Move):
    expected: Snapshot
    wrapper: Nat
    metadata: Nat
@dataclass(frozen=True)
class Discard(Move): pass
@dataclass(frozen=True)
class Detach(Move): pass
@dataclass(frozen=True)
class Close(Move): pass
@dataclass(frozen=True)
class Retire(Move): pass

def step(s:State,m:Move)->State:
    match m:
        case Publish(expected,wrapper,metadata): return publish(s,expected,wrapper,metadata)
        case Discard(): return discard(s)
        case Detach(): return detach(s)
        case Close(): return close(s)
        case Retire(): return retire(s)

def run(s:State,moves:list[Move])->State:
    match moves:
        case []: return s
        case [first,*rest]: return run(step(s,first),rest)
'''.lstrip('\n')

if __name__ == '__main__':
    sys.stdout.write(translate())
