"""Project the Java no-handler throw route and shared pass marker into checked terms.

The projection is deliberately limited to the no-handler route and common terminal resume. It recognizes
all statements of the two emitting helpers, the owning operand selection,
and the actual throw statement. An unrecognized emitter or cleanup operation
fails closed. The managed handle implementation is a source-bound premise,
not a proof of collector behavior or of emitted machine code.
"""
import ast
import hashlib
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
LOWERING = ROOT / "frontends/java/source_object_lowering.py"
UNWIND = ROOT / "ir/unwinding.py"
BACKEND = ROOT / "backend/self_backend_unwind.py"
MANAGED_IR = ROOT / "ir/managed.py"
MANAGED_RUNTIME = ROOT / "runtime/py/py_shared_managed.py"
LIBRARY = ROOT / "frontends/java/object_library_lang.py"
OUTPUT = Path(__file__).with_name("java_throw_source.py")
TRAPS = "java/lang/PccRuntime"


def body(node):
    nodes = node.body
    if isinstance(nodes[0], ast.Expr) and isinstance(nodes[0].value, ast.Constant):
        nodes = nodes[1:]
    return nodes


def exact(node, text):
    actual = ast.unparse(node)
    expected = ast.unparse(ast.parse(text).body[0])
    if actual != expected:
        raise ValueError("unsupported Java throw projection: " + actual)


def methods(tree, owner):
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == owner)
    return {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}


def number(node):
    if not (isinstance(node, ast.Call) and ast.unparse(node.func) == "ir.Constant"
            and len(node.args) == 2 and ast.unparse(node.args[0]) == "I32"
            and isinstance(node.args[1], ast.Constant) and type(node.args[1].value) is int
            and node.args[1].value >= 0):
        raise ValueError("unsupported Java throw integer")
    return node.args[1].value


def signed_number(node):
    if not (isinstance(node, ast.Call) and ast.unparse(node.func) == "ir.Constant"
            and len(node.args) == 2 and ast.unparse(node.args[0]) == "I32"):
        raise ValueError("unsupported Java boundary integer")
    value = ast.literal_eval(node.args[1])
    if type(value) is not int:
        raise ValueError("unsupported Java boundary integer")
    return value


def integer_term(value):
    if value < 0:
        return f"nonneg(0) - nonneg({-value})"
    return f"nonneg({value})"


def arguments(node, callee):
    if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
        raise ValueError("unsupported Java throw call")
    call = node.value
    if ast.unparse(call.func) != callee or call.keywords:
        raise ValueError("unsupported Java throw call: " + ast.unparse(node))
    return call.args


def owner(node):
    name = ast.unparse(node)
    if name == "value":
        return "value"
    if name == "NULL":
        return "Null()"
    raise ValueError("unprojectable Java throw handle: " + name)


def ending(node):
    text = ast.unparse(node)
    if text == "b.unreachable()":
        return True
    if text == "b.ret_void()":
        return False
    raise ValueError("unsupported Java terminal edge: " + text)


def const(tree, name):
    for x in tree.body:
        if isinstance(x, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in x.targets):
            return ast.literal_eval(x.value)
    raise ValueError("missing neutral walker source " + name)


def digest(node):
    return hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()


def traps(library):
    """The Java class that throws for a null and reports what nobody caught.
    No other class of the library is on the way of a throw without a handler."""
    found = [ast.literal_eval(node.value) for node in library.body if isinstance(node, ast.Assign)
             and ast.unparse(node.targets[0]) == f"SOURCES[{TRAPS!r}]"]
    if len(found) != 1:
        raise ValueError("Java terminal class changed")
    return found[0]


def source_premises():
    """Bind the current existing root contract and null/report library owners."""
    runtime = {x.name: x for x in ast.parse(MANAGED_RUNTIME.read_text()).body if isinstance(x, ast.FunctionDef)}
    ir = methods(ast.parse(MANAGED_IR.read_text()), "ManagedRuntime")
    # Check registration and publication, not just a spelling of the API.
    for name, fragment in (
        ("_new_handle", "token = root_register(ptr_add(handle, H_OBJECT))"),
        ("_clone_object", "handle = _new_handle()"),
        ("_clone_object", "store_ptr(handle, H_OBJECT, obj)"),
        ("pcc_rt_managed_alloc", "store_ptr(handle, H_OBJECT, obj)"),
        ("pcc_rt_managed_clone", "return _clone_object(obj, output)"),
        ("pcc_rt_managed_drop", "root_unregister(load_ptr(handle, H_REGISTRATION))"),
    ):
        if not any(ast.unparse(x) == fragment for x in ast.walk(runtime[name])):
            raise ValueError("managed handle premise changed: " + name)
    for name, symbol in (("clone", "pcc_rt_managed_clone"), ("drop", "pcc_rt_managed_drop"),
                         ("allocate", "pcc_rt_managed_alloc")):
        if symbol not in ast.unparse(ir[name]):
            raise ValueError("managed Java lowering premise changed: " + name)
    lib = traps(ast.parse(LIBRARY.read_text()))
    if 'static void nullReference() { throw new NullPointerException(); }' not in lib:
        raise ValueError("Java null conversion changed")
    if 'static void uncaught(Throwable error)' not in lib or 'halt(1);' not in lib:
        raise ValueError("Java terminal reporting changed")
    return [(MANAGED_RUNTIME.relative_to(ROOT).as_posix() + ':' + name, digest(runtime[name])) for name in
            ("_new_handle", "_clone_object", "pcc_rt_managed_alloc", "pcc_rt_managed_clone", "pcc_rt_managed_drop")] + [
        (MANAGED_IR.relative_to(ROOT).as_posix() + ':' + name, digest(ir[name])) for name in ("clone", "drop", "allocate", "owning_call")
    ] + [(LIBRARY.relative_to(ROOT).as_posix() + ':' + TRAPS, hashlib.sha256(lib.encode()).hexdigest())]


def translate(path=LOWERING, unwind_path=UNWIND):
    ms = methods(ast.parse(Path(path).read_text()), "ObjectLowerer")
    own = body(ms["own"])
    if len(own) != 2:
        raise ValueError("unsupported owning operand")
    exact(own[0], "value, owned = self.value(node)")
    ret = own[1]
    if (not isinstance(ret, ast.Return) or not isinstance(ret.value, ast.Call)
            or ast.unparse(ret.value.func) != 'self.acquire_pending' or len(ret.value.args) != 1
            or ret.value.keywords or not isinstance(ret.value.args[0], ast.IfExp)):
        raise ValueError("unsupported owning operand selection")
    selection = ret.value.args[0]
    pending = body(ms['acquire_pending'])
    if len(pending) != 2:
        raise ValueError('unsupported pending acquisition dispatch')
    exact(pending[0], 'frame = self.current_catch_frame()')
    exact(pending[1], 'return frame.acquire(value) if frame is not None else value')
    if ast.unparse(selection.test) != "owned":
        raise ValueError("unsupported owning operand condition")
    def selected(node):
        value = ast.unparse(node)
        if value == "value":
            return "value"
        if value == "self.runtime.clone(self.builder, value)":
            return "clone"
        raise ValueError("unsupported owning operand arm")
    owned, borrowed = selected(selection.body), selected(selection.orelse)
    transfer = [x for x in ast.walk(ms["statement"]) if isinstance(x, ast.If)
                and ast.unparse(x.test) == "kind == 'throw'"]
    if len(transfer) != 1 or len(transfer[0].body) != 1:
        raise ValueError("unsupported throw statement ownership")
    exact(transfer[0].body[0], "self.throw_handle(self.own(node.children[0]))")

    dispatch = body(ms['language_call'])
    if len(dispatch) != 4:
        raise ValueError('unprojectable Java frame call dispatch')
    for statement, expected in zip(dispatch, (
        'frame = self.current_catch_frame()',
        'if self.initializer_boundary is not None:\n    handler = frame.active if frame is not None else None\n    self.initializer_boundary.record(self.function, function, handler, self.method.token)',
        'if frame is None:\n    return self.pass_call(function, arguments, builder)',
        'return frame.call(function, arguments, self.builder if builder is None else builder)',
    )):
        exact(statement, expected)
    call = body(ms["pass_call"])
    if len(call) != 4:
        raise ValueError("unsupported pass-marker emitter")
    exact(call[0], "b = self.builder if builder is None else builder")
    exact(call[1], "site = self.runtime.external(SITE, ir.VoidType(), [I32])")
    marker_args = arguments(call[2], "b.call")
    if len(marker_args) != 2 or ast.unparse(marker_args[0]) != "site" or not isinstance(marker_args[1], ast.List) or len(marker_args[1].elts) != 1:
        raise ValueError("unsupported pass-marker call")
    marker = number(marker_args[1].elts[0])
    exact(call[3], "return b.call(function, arguments)")

    t = body(ms["throw_handle"])
    if len(t) != 11:
        raise ValueError("unprojectable throw route or cleanup")
    exact(t[0], 'if self.initializer_boundary is not None:\n    self.initializer_boundary.throws.add(self.function)')
    for i, text in enumerate((
        "b = self.builder", 'throwing = self.function.append_basic_block("throw_nonnull")',
        'null_throw = self.function.append_basic_block("throw_null")',
        'b.cbranch(b.icmp_unsigned("==", value, NULL), null_throw, throwing)',
        'b.position_at_end(null_throw)',
        'self.language_call(self.library(TRAPS, "nullReference", "()V"), [])',
    ), 1):
        exact(t[i], text)
    null_terminal = ending(t[7])
    exact(t[8], 'b.position_at_end(throwing)')
    exact(t[9], 'current = self.current_catch_frame()')
    exact(t[10], 'if current is not None:\n    current.raise_nonnull(value)\nelse:\n    self.resume_throw(value)')
    resume = body(ms['resume_throw'])
    if len(resume) != 7:
        raise ValueError('unprojectable Java resume route')
    exact(resume[0], 'b = self.builder')
    exact(resume[1], 'frame = self.runtime.external("llvm.frameaddress.p0", POINTER, [I32])')
    exact(resume[2], 'unwind = self.runtime.external("__pcc_unwind", ir.VoidType(), [POINTER, POINTER])')
    frame = resume[3]
    if not isinstance(frame, ast.Assign) or ast.unparse(frame.targets[0]) != "frame_pointer" or not isinstance(frame.value, ast.Call) or ast.unparse(frame.value.func) != "b.call" or len(frame.value.args) != 2 or ast.unparse(frame.value.args[0]) != "frame" or not isinstance(frame.value.args[1], ast.List) or len(frame.value.args[1].elts) != 1:
        raise ValueError("unsupported frame-address route")
    frame_index = number(frame.value.args[1].elts[0])
    walk = arguments(resume[4], "b.call")
    if len(walk) != 2 or ast.unparse(walk[0]) != "unwind" or not isinstance(walk[1], ast.List) or len(walk[1].elts) != 2 or ast.unparse(walk[1].elts[1]) != "frame_pointer":
        raise ValueError("unsupported neutral walker route")
    walk_owner = owner(walk[1].elts[0])
    exact(resume[5], 'self.uncaught(b, value)')
    # The end that the engine's own unwinding reaches on wasm64 reports the same way.
    exact(resume[6], 'if is_wasm64_triple(self.module.triple) and "__pcc_unwind_ended" not in self.module.globals:\n'
                     '    ended = ir.Function(self.module, ir.FunctionType(ir.VoidType(), [POINTER]), "__pcc_unwind_ended")\n'
                     '    ended.linkage = "weak"\n'
                     '    self.uncaught(ir.IRBuilder(ended.append_basic_block("entry")), ended.args[0])')
    uncaught = body(ms['uncaught'])
    if len(uncaught) != 2 or [item.arg for item in ms['uncaught'].args.args] != ["self", "b", "value"]:
        raise ValueError('unprojectable Java terminal report')
    report = arguments(uncaught[0], "b.call")
    if len(report) != 2 or ast.unparse(report[0]) != "self.library(TRAPS, 'uncaught', '(Ljava/lang/Throwable;)V')" or not isinstance(report[1], ast.List) or len(report[1].elts) != 1:
        raise ValueError("unsupported terminal report route")
    report_owner = owner(report[1].elts[0]); terminal = ending(uncaught[1])
    # Every user object-domain method has an internal body and the original
    # public ABI thunk. Check the complete boundary emitter and the mapping
    # from internal calls/vtables to bodies, not an inferred language identity.
    f = body(ms["function_of"])
    if len(f) != 3:
        raise ValueError("unprojectable Java method owner")
    exact(f[0], "key = method_key(method)")
    exact(f[1], 'if key not in self.functions:\n    receiver = [] if "static" in method.modifiers else [POINTER]\n    signature = ir.FunctionType(self.lane(method.result), [*receiver, *(self.lane(dtype) for dtype in method.parameter_types)])\n    foreign_entry = not self.project.is_library(self.project.program_of(method.owner))\n    symbol = method_body_symbol(*key) if foreign_entry else method_symbol(*key)\n    function = ir.Function(self.module, signature, symbol)\n    function.linkage = "internal"\n    self.functions[key] = function\n    self.pending.append((self.lower_method, method, function))\n    if foreign_entry:\n        self.export_boundary(key, signature, function)')
    exact(f[2], "return self.functions[key]")
    q = body(ms["export_boundary"])
    if len(q) != 6:
        raise ValueError("unprojectable Java public boundary")
    exact(q[0], 'function = ir.Function(self.module, signature, method_symbol(*key))')
    exact(q[1], 'b = ir.IRBuilder(function.append_basic_block("foreign_entry"))')
    exact(q[2], 'site = self.runtime.external(SITE, ir.VoidType(), [I32])')
    marker_args = arguments(q[3], "b.call")
    if len(marker_args) != 2 or ast.unparse(marker_args[0]) != "site" or not isinstance(marker_args[1], ast.List) or len(marker_args[1].elts) != 1:
        raise ValueError("unsupported Java boundary mark")
    boundary_marker = signed_number(marker_args[1].elts[0])
    boundary_call = q[4]
    if not isinstance(boundary_call, ast.Assign) or ast.unparse(boundary_call.targets[0]) != "result" or not isinstance(boundary_call.value, ast.Call) or ast.unparse(boundary_call.value.func) != "b.call" or len(boundary_call.value.args) != 2 or ast.unparse(boundary_call.value.args[0]) != "body" or ast.unparse(boundary_call.value.args[1]) != "list(function.args)" or len(boundary_call.value.keywords) != 1 or boundary_call.value.keywords[0].arg != "tail" or not isinstance(boundary_call.value.keywords[0].value, ast.Constant) or type(boundary_call.value.keywords[0].value.value) is not bool:
        raise ValueError("unsupported Java foreign ABI call")
    boundary_tail = boundary_call.value.keywords[0].value.value
    exact(q[5], "if signature.return_type == ir.VoidType():\n    b.ret_void()\nelse:\n    b.ret(result)")
    artifact = ast.parse((ROOT / "frontends/java/artifact.py").read_text())
    private_symbol = next(x for x in artifact.body if isinstance(x, ast.FunctionDef) and x.name == 'method_body_symbol')
    pb = body(private_symbol)
    if len(pb) != 1:
        raise ValueError("unsupported Java private body symbol")
    exact(pb[0], 'return method_symbol(class_name, name, descriptor) + "_body"')
    runtime = methods(ast.parse((ROOT / "frontends/java/source_object_runtime.py").read_text()), "ObjectRuntime")
    if not any(ast.unparse(x) == "entries[index] = self.lowerer.function_of(self.project.implementation(program, method))" for x in ast.walk(runtime['bind_entries'])):
        raise ValueError("unprojectable Java virtual body binding")
    # A site intrinsic must keep an ordinary frame even when an optimizer
    # would tail-call a forwarding function. This is the existing planner.
    tail_path = ROOT / "backend/self_backend_aarch64_darwin_tail_calls.py"
    planner = next(x for x in ast.parse(tail_path.read_text()).body if isinstance(x, ast.FunctionDef) and x.name == 'plan_aarch64_tail_calls')
    tail_guard = ast.unparse(ast.parse('if kernel.call_flags(call_id) & (CALL_FLAG_FRAME_PROTOCOL | CALL_FLAG_LLVM_INTRINSIC):\n    return').body[0])
    if not any(ast.unparse(x) == tail_guard for x in ast.walk(planner)):
        raise ValueError("Java boundary lost its non-tail planner premise")
    # The neutral walker is C text compiled with the owned compiler. Validate
    # its complete restricted body and read the actual pass mark value.
    uw = ast.parse(Path(unwind_path).read_text())
    c = ''.join(const(uw, '_FRAME_WALKER').split())
    match = re.fullmatch(r'__attribute__\(\(weak\)\)void__pcc_unwind\(void\*exception,void\*frame_pointer\)\{unsignedlong\*frame=\(unsignedlong\*\)frame_pointer;for\(;;\)\{unsignedlongentry=entry_point\(frame\[1\]\);frame=\(unsignedlong\*\)frame\[0\];if\(!entry\|\|!frame\)break;if\(entry!=(\d+)\)__builtin_pcc_unwind\(frame,entry,exception\);\}\}', c)
    if not match:
        raise ValueError("unprojectable neutral frame walker")
    decoded = int(match.group(1))
    for source_name, pattern in (
        ('_X86_64_MARK', r'if\s*\(code\[2\]\s*==\s*0x90\)\s*return\s+(\d+)\s*;'),
        ('_AARCH64_MARK', r'if\s*\(code\[0\]\s*==\s*0xd503201fU\)\s*return\s+(\d+)\s*;'),
    ):
        found = re.search(pattern, const(uw, source_name))
        if not found or int(found.group(1)) != decoded:
            raise ValueError("inconsistent pass-mark decoder")
    # Bind the IR site-to-pass selector and each emitted machine mark. Exact
    # binary layout/return-address behavior is checked by native witnesses.
    backend = {x.name: x for x in ast.parse(BACKEND.read_text()).body if isinstance(x, ast.FunctionDef)}
    selector = body(backend['begin_site'])
    if len(selector) != 2:
        raise ValueError("unprojectable backend pass selector")
    exact(selector[0], 'number = site_number(callee, args)')
    exact(selector[1], 'if number < 0:\n    func.unwind_mark = ""\nelse:\n    func.unwind_mark = entry_label(function_symbol, number, local) if number else "pass"')
    paths = ((ROOT / "backend/self_backend_x86_intrinsics.py", "unwind_mark_lines",
              ('return ["  test esp, esp", "  nop" if mark == "pass" else "  je " + mark]',)),
             (ROOT / "backend/self_backend_aarch64_darwin_calls.py", "_unwind_mark_lines",
              ('if mark == "pass":\n    return [emitted_fixed_instruction_line("nop")]',)))
    premises = source_premises() + [(BACKEND.relative_to(ROOT).as_posix() + ':begin_site', digest(backend['begin_site'])),
        ('frontends/java/artifact.py:method_body_symbol', digest(private_symbol)),
        ('frontends/java/source_object_runtime.py:bind_entries', digest(runtime['bind_entries'])),
        (tail_path.relative_to(ROOT).as_posix() + ':plan_aarch64_tail_calls', digest(planner))]
    for source_path, name, checks in paths:
        fn = next(x for x in ast.parse(source_path.read_text()).body if isinstance(x, ast.FunctionDef) and x.name == name)
        for check in checks:
            expected = ast.unparse(ast.parse(check).body[0])
            if not any(ast.unparse(x) == expected for x in ast.walk(fn)):
                raise ValueError("unprojectable native pass mark: " + name)
        premises.append((source_path.relative_to(ROOT).as_posix() + ':' + name, digest(fn)))
    headers = '\n'.join('# ' + name + ' ' + sha for name, sha in premises)
    return f'''"""Java throw-only trace, projected from the actual lowering and neutral walker.

Generated by python -m pcc.proof.extract_java_throw. No catch, finally or
moving collector theorem is claimed. Managed owning handles and valid live
frame records are premises; the kernel checks the projected terminal route.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import Null, Ptr
from pcc.proof.runtime import Bool, Data, Int, Nat, nonneg

{headers}

class Delivery(Data):
    pass

@dataclass(frozen=True)
class Reported(Delivery):
    walker_owner: Ptr
    frame_index: Nat
    report_owner: Ptr
    terminal: Bool

@dataclass(frozen=True)
class NullReference(Delivery):
    marker: Nat
    terminal: Bool


def own_operand(owned: Bool, value: Ptr, clone: Ptr) -> Ptr:
    return {owned} if owned else {borrowed}


def pass_site() -> Nat:
    return {marker}


def decoded_pass() -> Nat:
    return {decoded}


def boundary_site() -> Int:
    return {integer_term(boundary_marker)}


def boundary_tail() -> Bool:
    return {boundary_tail}


def throw_null() -> Delivery:
    return NullReference(pass_site(), {null_terminal})


def throw_nonnull(value: Ptr) -> Delivery:
    return Reported({walk_owner}, {frame_index}, {report_owner}, {terminal})
'''


if __name__ == "__main__":
    text = translate()
    if len(sys.argv) == 2 and sys.argv[1] == "--check":
        if OUTPUT.read_text() != text:
            raise SystemExit("Java throw projection is stale")
    else:
        OUTPUT.write_text(text)
