"""Project the ordinary Java catch ownership protocol from actual lowerer ASTs.

The generated terms represent *registered handle tokens* and the per-slot
clear/drop event sequence. The extractor recognizes the actual cleanup,
publication and selection emitters; changed core order either produces a
changed term or is rejected here. The rest of the owning expression inventory,
callee/guard classification, source flow and pre-existing runtime/mark ABI are
locked to the reviewed source. This is not a proof of target code generation,
an arbitrary changed Python emitter, or a concurrent collector.
"""
from pathlib import Path
import ast
import copy
import hashlib
import sys

from .extract_java_throw import ROOT, LOWERING, body, digest, exact, methods, translate as throw_projection

FRAME = ROOT / 'frontends/java/source_exception_lowering.py'
OUTPUT = Path(__file__).with_name('java_catch_source.py')
CORE = frozenset(('call', 'raise_nonnull', 'bind', 'drop_slots', 'finish'))
# Each hash pins the full AST outside the core emitters translated below.
# Reviewed as a closed inventory: all normal acquisitions/moves, the entry
# slots, branch joins, borrowed slots, graph/guard gates and typed catch flow.
# Do not roll these forward without auditing those owners again.
LOCKS = {
    # The terminal report of resume_throw is a method of its own, which the
    # wasm64 end of an unwinding shares, and every program target is admitted.
    # Neither adds an owner, a slot or a catch edge.
    'lowerer': 'c759da43870253a12ea1218a9d5119dd695f2ee17f349f1164c51f23c5ee54d9',
    'frame': '0e14a2cf6e80d4bb96b0ae726049a27f4de84bcbd89e70a9a020e94721703f73',
    'sema': '0d591e632ef7107b1a9af1b214b964d4ce3e79f6aa5c6d1e69a93f9bbaab1917',
    # Includes the reviewed annotation and ordinary explicit generic method
    # parser routes. No new catch-owned slot or lowerer route is introduced.
    # Nor does the entry's `String[] args`, which is parsed and not modeled.
    'parser': '45c15cd4daefc55c2dc4f7126d5c33b4e87275993c1552a039fa2bb0633882ac',
    # The refusal of a token that starts no expression says what it found; what
    # the parser accepts is the same.
    'base_parser': '3630c1d21494aa1dedbf0726b69ac950d00d0b244e2609d479f17d9c5af53e22',
    'base_sema': '201e38663dfa4ef2d18e8b4f54ca73e6da3e00167308b5bb6932b8fd49f6d29c',
    'object_project': '6671798bacb01aec6f68e76ce6be3cb04945a2dd3bb499e8ff7ff996c971bd74',
    # c3354dd6 extends checked metadata to actual constructor targets.
    # It still binds canonical uses before class checks and never adds
    # an executable owner, slot or catch edge. The annotated constructor/
    # catch differential checks the emitted executable IR and live results.
    'annotation_owner': 'c64ec99366f356d684a66e803074b311071d5d516da3d2e7001469353c8ce656',
    'object_types': '97b16fcd20614a282571a2420133d86fc12ca4fa7e198710c46b31fe46d7194c',
    'types': '0cac7f06c95b9ab620c16e29aa218ce4f434f4e3a6f629be76ea07729fb6c8d1',
    'blank_final': '769ecd06b22cc8312fe3b7a8218d864bac4b311ccebb93c4f6d97da61ef0c47d',
    # `halt` ends a program through PlatformOutput.exit: the same instructions as
    # before on every target but Windows, which had none. No unwinding passes it.
    # The bodies of the owned `native` methods are outside the digest:
    # leaf_methods reads them instead.
    'runtime': 'aad9aeca0943ed6d5bbedd6308f7b432e92656d21242e4bf14a0d2d8df50d602',
    'managed_ir': '9ffd9fd8541e5808262ca871d1c138518750f9e1861c0417bfacfa144e717cb2',
    'managed_runtime': '899ef70ae9caeb1ecc787d72917624873a3746bc8055b72f05417b4b5f6c2c15',
    'backend': 'e88d3b9d9f9b1eb049a91a6caa11290417dc002aed8951f25728e1498e65ef07',
}


def locked_digest(tree, owner='', excluded=frozenset()):
    cloned = copy.deepcopy(tree)
    if owner:
        cls = next(x for x in cloned.body if isinstance(x, ast.ClassDef) and x.name == owner)
        cls.body = [x for x in cls.body if not (isinstance(x, ast.FunctionDef) and x.name in excluded)]
    return digest(cloned)


# What the body of a native method may reach of the runtime that emits it. None
# of these takes, moves or drops a handle but `clone`, which only hands a new
# one to the caller as the result.
LEAF_PARTS = frozenset((
    'module', 'output', 'payload', 'element_count', 'descriptor_word', 'string', 'move', 'initialization_depth', 'clone',
))
LEAF_BINDINGS = frozenset(('call', 'word_call', 'unary_instruction'))


def leaf_methods(runtime, managed, bindings):
    """The native methods and the copy of scalar bytes own nothing: they read
    the handles that the caller keeps and enter no code that can throw."""
    body_of_natives = methods(runtime, 'ObjectRuntime')['intrinsic']
    for emitter in (body_of_natives, methods(managed, 'ManagedRuntime')['move']):
        for node in ast.walk(emitter):
            if not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Name):
                continue
            if (node.value.id == 'self' and node.attr not in LEAF_PARTS
                    or node.value.id == 'stdlib_bindings' and node.attr not in LEAF_BINDINGS):
                raise ValueError('unreviewed Java catch source inventory: native method reaches ' + ast.unparse(node))
    handles = [node for node in ast.walk(body_of_natives) if isinstance(node, ast.Attribute) and node.attr == 'clone']
    given = [node for node in ast.walk(body_of_natives) if ast.unparse(node) == 'b.ret(self.clone(b, self.string(b, record)))']
    if len(handles) != len([node for node in given if isinstance(node, ast.Call)]):
        raise ValueError('unreviewed Java catch source inventory: a native method keeps a handle')
    declare, = (node for node in bindings.body if isinstance(node, ast.FunctionDef) and node.name == 'declare')
    if not any(isinstance(node, ast.If) and ast.unparse(node.test) == 'spec.blocks or spec.allocates'
               and isinstance(node.body[0], ast.Raise) for node in declare.body):
        raise ValueError('unreviewed Java catch source inventory: shared runtime calls may allocate')


def lock_sources(lowering, frame):
    runtime = ast.parse((ROOT/'frontends/java/source_object_runtime.py').read_text())
    managed = ast.parse((ROOT/'ir/managed.py').read_text())
    leaf_methods(runtime, managed, ast.parse((ROOT/'ir/stdlib_bindings.py').read_text()))
    trees = {
        'lowerer': locked_digest(lowering, 'ObjectLowerer', {'try_statement'}),
        'frame': locked_digest(frame, 'CatchFrame', CORE),
        'sema': digest(ast.parse((ROOT/'frontends/java/source_object_sema.py').read_text())),
        'parser': digest(ast.parse((ROOT/'frontends/java/source_object_syntax.py').read_text())),
        'base_parser': digest(ast.parse((ROOT/'frontends/java/source_syntax.py').read_text())),
        'base_sema': digest(ast.parse((ROOT/'frontends/java/source_sema.py').read_text())),
        'object_project': digest(ast.parse((ROOT/'frontends/java/source_object_project.py').read_text())),
        'annotation_owner': digest(ast.parse((ROOT/'frontends/java/source_annotation_metadata.py').read_text())),
        'object_types': digest(ast.parse((ROOT/'frontends/java/source_object_types.py').read_text())),
        'types': digest(ast.parse((ROOT/'frontends/java/source_types.py').read_text())),
        'blank_final': digest(ast.parse((ROOT/'frontends/java/source_blank_final.py').read_text())),
        'runtime': locked_digest(runtime, 'ObjectRuntime', {'intrinsic'}),
        'managed_ir': locked_digest(managed, 'ManagedRuntime', {'move'}),
        'managed_runtime': digest(ast.parse((ROOT/'runtime/py/py_shared_managed.py').read_text())),
        'backend': digest(ast.parse((ROOT/'backend/self_backend_unwind.py').read_text())),
    }
    for key, value in trees.items():
        if value != LOCKS[key]:
            raise ValueError('unreviewed Java catch source inventory: ' + key + ' ' + value)
    return trees


def require_body(node, expected):
    actual = body(node)
    if len(actual) != len(expected):
        raise ValueError('unsupported Java catch emitter: ' + node.name)
    for statement, text in zip(actual, expected):
        exact(statement, text)


def project_events(statements, available):
    """Read actual operations in source order, never sort or infer missing events."""
    found = []
    for statement in statements:
        spelling = ast.unparse(statement)
        if spelling not in available:
            raise ValueError('unprojectable exception owner operation: ' + spelling)
        found.append(available[spelling])
    if len(found) != len(available) or len(set(found)) != len(available):
        raise ValueError('missing or duplicate exception owner operation')
    return '[' + ', '.join(found) + ']'


def translate(lowering_path=LOWERING, frame_path=FRAME):
    # Preserve the separately checked public foreign boundary and terminal
    # frame-address/opaque-owner theorem of J1 at the actual source.
    throw_projection(lowering_path)
    lowerer = ast.parse(Path(lowering_path).read_text())
    frame = ast.parse(Path(frame_path).read_text())
    locks = lock_sources(lowerer, frame)
    f = methods(frame, 'CatchFrame')
    drop = body(f['drop_slots'])
    if len(drop) != 2 or not isinstance(drop[1], ast.For):
        raise ValueError('unprojectable pending slot scan')
    exact(drop[0], 'b = self.lowerer.builder')
    loop = drop[1]
    if ast.unparse(loop.target) != 'slot' or loop.orelse or len(loop.body) != 3:
        raise ValueError('unprojectable pending slot scan body')
    reverse = ast.unparse(loop.iter)
    if reverse not in ('reversed(slots)', 'slots'):
        raise ValueError('unknown pending slot iteration order')
    exact(loop.body[0], 'value = b.load(slot)')
    pair = project_events(loop.body[1:], {'b.store(NULL, slot)':'Clear(index)', 'self.lowerer.runtime.drop(b, value)':'Drop(owner)'})
    bind = body(f['bind'])
    if len(bind) != 5:
        raise ValueError('unprojectable catch binding')
    exact(bind[0], 'b = self.lowerer.builder')
    exact(bind[1], 'previous = b.load(slot)')
    binding = project_events(bind[2:], {'b.store(value, slot)':'InstallCatch(owner)', 'b.store(NULL, self.exception)':'ClearDelivery()', 'self.lowerer.runtime.drop(b, previous)':'Drop(previous)'})
    raise_body = body(f['raise_nonnull'])
    if len(raise_body) != 4:
        raise ValueError('unprojectable local throw')
    exact(raise_body[0], 'b = self.lowerer.builder')
    raising = project_events(raise_body[1:], {'b.store(value, self.exception)':'InstallDelivery(owner)', 'self.move(value, required=True)':'ClearPending()', 'b.branch(self.cleanup())':'EnterCleanup()'})
    call = body(f['call'])
    if len(call) != 16:
        raise ValueError('unprojectable landing call')
    for stmt, spelling in zip(call[:11], (
        'self.number += 1', 'number = ir.Constant(I32, self.number)', 'b = builder',
        'site = self.lowerer.runtime.external(SITE, ir.VoidType(), [I32])',
        'landing = self.lowerer.runtime.external(LANDING, POINTER, [I32])',
        'b.call(site, [number])', 'result = b.call(function, arguments)', 'owner = b.call(landing, [number])',
        'incoming = self.function.append_basic_block("exception_incoming")',
        'normal = self.function.append_basic_block("exception_normal")',
        'b.cbranch(b.icmp_unsigned("==", owner, NULL), normal, incoming)',
    )):
        exact(stmt, spelling)
    exact(call[11], 'b.position_at_end(incoming)')
    incoming = project_events(call[12:14], {'b.store(owner, self.exception)':'InstallDelivery(owner)', 'b.branch(self.cleanup())':'EnterCleanup()'})
    # The normal branch must be sealed before the return of the actual call
    # result. Check these separately rather than accepting a second call.
    exact(call[14], 'b.position_at_end(normal)')
    exact(call[15], 'return result')
    m = methods(lowerer, 'ObjectLowerer')
    selection = body(m['try_statement'])
    if len(selection) != 15:
        raise ValueError('unprojectable ordinary catch dispatch')
    # Exact source order and actual branch polarity, enclosing target, and
    # catch-binding transfer are part of the theorem's matching premise.
    for statement, text in zip(selection, (
        'frame = self.current_catch_frame()',
        'if frame is None:\n    raise AssertionError("checked try has no Java exception frame")',
        'body, *catches = node.children', 'outer = frame.active',
        'dispatch = self.function.append_basic_block("catch_dispatch")',
        'done = self.function.append_basic_block("try_done")', 'frame.active = dispatch',
        'try:\n    self.statement(body)\nfinally:\n    frame.active = outer',
        'if not self.builder.block.is_terminated:\n    self.builder.branch(done)',
        'self.builder.position_at_end(dispatch)', 'value = self.builder.load(frame.exception)',
        'for clause in catches:\n    parameter, handler = clause.children\n    selected = self.function.append_basic_block("catch_selected")\n    next_clause = self.function.append_basic_block("catch_next")\n    conforms = self.runtime.conforms(self.builder, value, parameter.dtype)\n    self.builder.cbranch(conforms, selected, next_clause)\n    self.builder.position_at_end(selected)\n    frame.bind(value, self.slots[parameter.symbol])\n    self.statement(handler)\n    if not self.builder.block.is_terminated:\n        self.builder.branch(done)\n    self.builder.position_at_end(next_clause)',
        'self.builder.branch(frame.target())', 'self.builder.position_at_end(done)',
        'if not node.completes:\n    self.builder.unreachable()',
    )):
        exact(statement, text)
    finish = body(f['finish'])
    if len(finish) != 11:
        raise ValueError('unprojectable frame cleanup finish')
    for statement, text in zip(finish[:6], (
        'if self.pending:\n    raise AssertionError("Java expression left a pending owner on a normal path")',
        'lowerer = self.lowerer', 'b = lowerer.builder', 'saved = b.block',
        'for target, block in self.cleanups.items():\n    b.position_at_end(block)\n    self.drop_slots(self.pending_slots)\n    b.branch(target)',
        'b.position_at_end(self.escape)',
    )): exact(statement, text)
    exact(finish[6], 'self.drop_slots(lowerer.owned_slots)')
    exact(finish[7], 'value = b.load(self.exception)')
    escaping = project_events(finish[8:10], {'b.store(NULL, self.exception)':'ClearDelivery()', 'lowerer.resume_throw(value)':'Resume(owner)'})
    exact(finish[10], 'b.position_at_end(saved)')
    scan = 'append(events, drop_pair(slot))' if reverse == 'reversed(slots)' else 'append(drop_pair(slot), events)'
    headers = '\n'.join('# ' + k + ' ' + v for k,v in locks.items())
    return f'''"""Generated Java catch source protocol. Owned handle tokens, not GC objects."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.lists import append
from pcc.proof.memory import Null, Ptr
from pcc.proof.runtime import Bool, Data, Nat

{headers}

class Slot(Data):
    pass

@dataclass(frozen=True)
class AtSlot(Slot):
    index: Nat
    owner: Ptr

class Action(Data):
    pass

@dataclass(frozen=True)
class Clear(Action):
    index: Nat

@dataclass(frozen=True)
class Drop(Action):
    owner: Ptr

@dataclass(frozen=True)
class InstallCatch(Action):
    owner: Ptr

@dataclass(frozen=True)
class InstallDelivery(Action):
    owner: Ptr

@dataclass(frozen=True)
class ClearDelivery(Action):
    pass

@dataclass(frozen=True)
class ClearPending(Action):
    pass

@dataclass(frozen=True)
class EnterCleanup(Action):
    pass

@dataclass(frozen=True)
class RetireLocals(Action):
    pass

@dataclass(frozen=True)
class Resume(Action):
    owner: Ptr

class Result(Data):
    pass

@dataclass(frozen=True)
class Cleaned(Result):
    slots: list[Slot]
    events: list[Action]
    locals: list[Slot]
    exception: Ptr


def drop_pair(slot: Slot) -> list[Action]:
    match slot:
        case AtSlot(index, owner):
            return {pair}


def finish_one(slot: Slot, rest: Result) -> Result:
    match slot, rest:
        case (AtSlot(index, owner), Cleaned(slots, events, locals, exception)):
            return Cleaned([AtSlot(index, Null()), *slots], {scan}, locals, exception)


def clean_pending(slots: list[Slot], locals: list[Slot], exception: Ptr) -> Result:
    match slots:
        case []:
            return Cleaned([], [], locals, exception)
        case [slot, *rest]:
            return finish_one(slot, clean_pending(rest, locals, exception))


def bind_owner(owner: Ptr, previous: Ptr) -> list[Action]:
    return {binding}


def raise_local(owner: Ptr) -> list[Action]:
    return {raising}


def capture_landing(owner: Ptr) -> list[Action]:
    return {incoming}


def escape_owner(owner: Ptr) -> list[Action]:
    return append([RetireLocals()], {escaping})

class Route(Data):
    pass

@dataclass(frozen=True)
class Selected(Route):
    index: Nat
    owner: Ptr

@dataclass(frozen=True)
class Enclosing(Route):
    owner: Ptr


def select(matches: list[Bool], owner: Ptr, index: Nat) -> Route:
    match matches:
        case []:
            return Enclosing(owner)
        case [found, *rest]:
            if found:
                return Selected(index, owner)
            return select(rest, owner, index + 1)
'''


if __name__ == '__main__':
    text = translate()
    if len(sys.argv) == 2 and sys.argv[1] == '--check':
        if OUTPUT.read_text() != text:
            raise SystemExit('Java catch projection is stale')
    else:
        OUTPUT.write_text(text)
