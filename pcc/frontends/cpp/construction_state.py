"""Bounded source-identity state proof for direct concrete member calls.

No EH lowering is implied. A candidate may be emitted only if every reachable
call has an exact concrete body (or an already-proved C1 contract), and unknown
writes invalidate facts. Only exact integer values within target ranges select
an arm. This owner never rewrites the emitted C AST or removes a call.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import integer_literal_type_name, integer_literal_value
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ArrayType, PointerType, canonical_type, unqualified


class Unproved(Exception):
    pass


class Number:
    def __init__(self, dtype, value):
        self.dtype = dtype
        self.value = value


class Address:
    def __init__(self, path, dtype, local=False):
        self.path = path
        self.dtype = dtype
        self.local = local


class Frame:
    def __init__(self):
        self.types = {}
        self.values = {}
        self.this_name = None


class Body:
    def __init__(self, symbol, body, this, params, calls):
        self.symbol = symbol
        self.body = body
        self.this = this
        self.params = params
        self.calls = calls


def record_member(parser, call, selected):
    # The caller records only a lowered direct ID, never a virtual slot or an
    # indirect pointer. Concrete class instantiation supplies the exact body.
    if getattr(selected, 'class_template_instance', None) is not None:
        parser.state_member_calls[call] = selected


def record_body(parser, symbol, body, this, params, calls=None):
    if this is not None:
        parser.state_member_bodies[symbol] = Body(symbol, body, this, params, calls or {})


def record_instance_body(parser, symbol, body, this, parameters, calls=None):
    """Bind argument positions of the concrete method, including unnamed parameters."""
    params = tuple((parameter.c_name, parameter.dtype) if parameter is not None else (None, None)
                   for parameter in parameters)
    record_body(parser, symbol, body, this, params, calls)


def defer_candidate(parser, symbol, body, coord):
    # Preserve the old unknown-only and free-call boundary. A special proof
    # is requested only for a concrete member edge actually in this body.
    pending = [body]
    while pending:
        node = pending.pop()
        if node in parser.state_member_calls:
            parser.state_pending_constructors[symbol] = coord
            return True
        pending.extend(child for _, child in node.children())
    return False


def finish(parser):
    for symbol, coord in parser.state_pending_constructors.items():
        try:
            proof = Proof(parser)
            body = parser.state_member_bodies[symbol]
            proof.execute(body, Address((), symbol.class_owner), [None] * len(body.params))
        except (Unproved, KeyError):
            raise CppDiagnostic('cpp.unsupported.destructor-subobjects',
                                'unknown construction effects require partial member exception cleanup', coord)
        symbol.closed_construction_body = True
        symbol.state_construction_pending = False


class Proof:
    def __init__(self, parser):
        self.parser = parser
        self.facts = {}
        self.active = set()
        self.remaining = 20000
        self.escaped = False
        self.loop_mode = False

    def tick(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise Unproved()

    def number(self, dtype, value):
        types = self.parser.types
        dtype = unqualified(dtype)
        if not isinstance(dtype, str) or not types.integral(dtype):
            return None
        if dtype == 'bool':
            return Number(dtype, int(bool(value)))
        bits = types.width(dtype)
        unsigned = types.unsigned(dtype)
        if value < (0 if unsigned else -(1 << (bits - 1))) or value >= (1 << (bits if unsigned else bits - 1)):
            # No wrap/implementation-defined narrowing is used to infer a branch.
            raise Unproved()
        return Number(dtype, value)

    def convert(self, dtype, value):
        if isinstance(value, Number):
            return self.number(dtype, value.value)
        if isinstance(value, Address) and isinstance(dtype, PointerType):
            if unqualified(dtype.pointee) == unqualified(value.dtype):
                return value
            if isinstance(value.dtype, ArrayType) and unqualified(dtype.pointee) == unqualified(value.dtype.element):
                # An array address retains its enclosing path for conservative
                # alias invalidation, not an invented pointer arithmetic fact.
                return value
        return None

    def scalar_type(self, node):
        if isinstance(node, c_ast.PtrDecl):
            return PointerType(self.scalar_type(node.type))
        if isinstance(node, c_ast.TypeDecl):
            if isinstance(node.type, c_ast.IdentifierType):
                if node.type.names == ['_Bool']:
                    return 'bool'
                try:
                    return canonical_type(node.type.names)
                except ValueError:
                    return None
            if isinstance(node.type, c_ast.Struct):
                # Only an exact nominal class already present in the bound
                # concrete bodies may be used in an address-preserving cast.
                for body in self.parser.state_member_bodies.values():
                    owner = body.symbol.class_owner
                    if owner.c_tag == node.type.name:
                        return owner
        return None

    def cast(self, dtype, value):
        # [conv.ptr] names the same subobject as the direct base initializer.
        # Resolve the existing physical slot, never an arbitrary pointer at
        # offset zero. Leave unrelated casts and empty bases unknown.
        if (isinstance(dtype, PointerType) and isinstance(value, Address)
                and not value.local and is_class_type(value.dtype)):
            from pcc.frontends.cpp.inheritance import base_slot
            slot = base_slot(unqualified(value.dtype).definition)
            if (slot is not None and not slot.empty
                    and unqualified(dtype.pointee) is slot.dtype):
                return self.field(value, slot.c_name)
        return self.convert(dtype, value)

    def field(self, base, name):
        if not isinstance(base, Address) or base.local or not is_class_type(base.dtype):
            return None
        owner = unqualified(base.dtype)
        if owner.is_union:
            return None
        # The shared inheritance owner emits a physical field only for a
        # nonempty direct base. Do not infer empty-base offsets or arbitrary
        # pointer casts, and reject any projection collision. The exact
        # declaring class and BaseSlot dtype establish the nominal identity.
        from pcc.frontends.cpp.inheritance import base_slot
        slot = base_slot(owner.definition)
        matching = [member for member in owner.definition.members if member.c_name == name]
        if slot is not None and not slot.empty and slot.c_name == name:
            if matching or not owner.complete or not slot.dtype.complete:
                return None
            return Address(base.path + (slot.c_name,), slot.dtype)
        if len(matching) == 1:
            return Address(base.path + (name,), matching[0].dtype)
        return None

    def location(self, node, frame, body):
        if isinstance(node, c_ast.ID):
            if node.name in frame.types:
                return Address((node.name,), frame.types[node.name], True)
            return None
        if isinstance(node, c_ast.StructRef):
            base = (self.eval(node.name, frame, body) if node.type == '->' else
                    self.location(node.name, frame, body))
            return self.field(base, node.field.name)
        if isinstance(node, c_ast.UnaryOp) and node.op == '*':
            value = self.eval(node.expr, frame, body)
            return value if isinstance(value, Address) else None
        if isinstance(node, c_ast.ArrayRef):
            base = self.eval(node.name, frame, body)
            index = self.eval(node.subscript, frame, body)
            if isinstance(base, Address) and isinstance(base.dtype, ArrayType) and isinstance(base.dtype.bound, int):
                if not self.loop_mode and isinstance(index, Number) and 0 <= index.value < base.dtype.bound:
                    return Address(base.path + (index.value,), base.dtype.element, base.local)
                if self.loop_mode:
                    # We retain no element facts. Any write through this direct
                    # array can invalidate its entire subobject, but not a
                    # distinct non-union field in a defined C++ execution.
                    return base
            return None
        # Evaluate effects of an unsupported lvalue; do not silently omit calls.
        self.unknown(node, frame, body)
        return None

    def load(self, address, frame):
        if not isinstance(address, Address):
            return None
        if address.local:
            value = frame.values.get(address.path[0])
            return None if self.loop_mode and not isinstance(value, Address) else value
        if isinstance(address.dtype, ArrayType) or is_class_type(address.dtype):
            return address
        return None if self.loop_mode or self.escaped else self.facts.get(address.path)

    def kill(self, path):
        for key in list(self.facts):
            if key[:len(path)] == path or path[:len(key)] == key:
                del self.facts[key]

    def store(self, address, value, frame):
        if not isinstance(address, Address):
            self.facts.clear()
            for name in frame.values:
                if name != frame.this_name:
                    frame.values[name] = None
            if isinstance(value, Address):
                self.escaped = True
            return
        if address.local:
            name = address.path[0]
            if name == frame.this_name:
                raise Unproved()
            frame.values[name] = None if self.loop_mode else self.convert(address.dtype, value)
            return
        self.kill(address.path)
        if isinstance(value, Address):
            # A local pointer escaping into object storage could later alias a
            # caller frame. Rooted object-address storage itself remains local.
            if value.local:
                raise Unproved()
            return
        if not self.loop_mode and not self.escaped:
            converted = self.convert(address.dtype, value)
            if isinstance(converted, Number):
                self.facts[address.path] = converted

    def execute(self, body, receiver, args):
        if (body.symbol in self.active or len(self.active) >= 16 or body.this is None
                or receiver.local or unqualified(receiver.dtype) is not body.symbol.class_owner
                or len(args) != len(body.params)):
            raise Unproved()
        frame = Frame()
        frame.this_name = body.this.c_name
        frame.types[frame.this_name] = body.this.dtype
        frame.values[frame.this_name] = receiver
        for (name, dtype), value in zip(body.params, args):
            if name is None:
                continue
            if name in frame.types or isinstance(value, Address) and value.local:
                raise Unproved()
            frame.types[name] = dtype
            frame.values[name] = self.convert(dtype, value)
        self.active.add(body.symbol)
        try:
            self.eval(body.body, frame, body)
        finally:
            self.active.remove(body.symbol)

    def call(self, node, frame, body):
        if self.loop_mode:
            raise Unproved()
        selected = body.calls.get(node)
        constructor = selected is not None
        if selected is None:
            selected = self.parser.state_member_calls.get(node)
        if selected is None or not isinstance(node.name, c_ast.ID) or node.name.name != selected.c_name:
            raise Unproved()
        if node.args is not None and any(not self.pure_call_argument(arg) for arg in node.args.exprs):
            raise Unproved()  # no unproved argument ordering
        args = [self.eval(arg, frame, body) for arg in node.args.exprs] if node.args is not None else []
        if not args or not isinstance(args[0], Address):
            raise Unproved()
        target = self.parser.state_member_bodies.get(selected)
        if target is None:
            # An already-proved C1 may be nonthrowing but its unknown effects
            # cannot manufacture facts. It must not be a deferred contract.
            from pcc.frontends.cpp.constructors import construction_cannot_escape
            if not constructor or not construction_cannot_escape(selected):
                raise Unproved()
            self.facts.clear()
            self.escaped = True
        else:
            # Analyze this concrete body with the same fresh receiver identity.
            self.execute(target, args[0], args[1:])
        # No caller-local value is used as a fact across a call. The receiver
        # address is immutably supplied by the C++ semantic owner.
        for name in frame.values:
            if name != frame.this_name:
                frame.values[name] = None
        return None

    def block(self, node, frame, body):
        previous = set(frame.types)
        result = None
        try:
            for item in node.block_items or []:
                result = self.eval(item, frame, body)
            if isinstance(result, Address) and result.local and result.path[0] not in previous:
                return None
            return result
        finally:
            for name in list(frame.types):
                if name not in previous:
                    del frame.types[name]
                    frame.values.pop(name, None)

    def pure(self, node):
        if node is None:
            return True
        pending = [node]
        while pending:
            item = pending.pop()
            self.tick()
            if isinstance(item, (c_ast.FuncCall, c_ast.Assignment, c_ast.Decl, c_ast.StmtExpr)):
                return False
            if isinstance(item, c_ast.UnaryOp) and item.op in ('++', '--', 'p++', 'p--'):
                return False
            pending.extend(child for _, child in item.children())
        return True

    def pure_call_argument(self, node):
        if self.pure(node):
            return True
        # [expr.add] uses two fresh locals to evaluate the pointer and
        # offset once. Their declarations do not affect argument order.
        # Still evaluate the entire expression in call(), and reject
        # effects in either initializer, including a hidden call or i++.
        if not isinstance(node, c_ast.StmtExpr) or not isinstance(node.stmt, c_ast.Compound):
            return False
        items = node.stmt.block_items or []
        if len(items) != 3:
            return False
        left, right, result = items
        return (isinstance(left, c_ast.Decl) and isinstance(right, c_ast.Decl)
                and left.name is not None and right.name is not None
                and left.name.startswith('__pcc_cpp_offset_l_')
                and right.name.startswith('__pcc_cpp_offset_r_')
                and left.init is not None and right.init is not None
                and self.pure(left.init) and self.pure(right.init)
                and isinstance(result, c_ast.BinaryOp) and result.op in ('+', '-')
                and isinstance(result.left, c_ast.ID) and result.left.name == left.name
                and isinstance(result.right, c_ast.ID) and result.right.name == right.name)

    def pure_lvalue(self, node):
        if self.pure(node):
            return True
        # parser._subscript_expression's owned scalar address projection:
        # *( { L = left; R = right; &P[I]; } ).  The local declarations
        # only capture already-pure operands in their source order.  Require
        # exact operand identities and reject any call/modification in either
        # initializer; a generic statement-expression is not admitted.
        if (not isinstance(node, c_ast.UnaryOp) or node.op != '*'
                or not isinstance(node.expr, c_ast.StmtExpr)
                or not isinstance(node.expr.stmt, c_ast.Compound)):
            return False
        items = node.expr.stmt.block_items or []
        if len(items) != 3:
            return False
        first, second, result = items
        if (not isinstance(first, c_ast.Decl) or not isinstance(second, c_ast.Decl)
                or first.name is None or second.name is None or first.name == second.name
                or first.init is None or second.init is None
                or not self.pure(first.init) or not self.pure(second.init)
                or not isinstance(result, c_ast.UnaryOp) or result.op != '&'
                or not isinstance(result.expr, c_ast.ArrayRef)):
            return False
        array = result.expr
        return (isinstance(array.name, c_ast.ID) and isinstance(array.subscript, c_ast.ID)
                and {array.name.name, array.subscript.name} == {first.name, second.name})

    def unknown(self, node, frame, body):
        # Unknown shapes cannot manufacture a value or execute unordered
        # effects. A pure expression may only lose a fact.
        if not self.pure(node):
            raise Unproved()
        return None

    def visit_children(self, node, frame, body):
        if node is not None:
            for _, child in node.children():
                self.eval(child, frame, body)
        return None

    def scan_loop(self, node, frame, body):
        if node is None:
            return None
        # An empty do body with an exact false, pure condition executes no
        # writes and cannot call. In particular it must not invalidate a
        # typed parameter already established by the direct-call proof.
        # Any body statement or unknown/side-effectful condition follows
        # the existing conservative may-write traversal.
        if (not self.loop_mode and isinstance(node, c_ast.DoWhile)
                and (isinstance(node.stmt, c_ast.EmptyStatement)
                     or isinstance(node.stmt, c_ast.Compound) and not node.stmt.block_items)
                and self.pure(node.cond)):
            condition = self.eval(node.cond, frame, body)
            if isinstance(condition, Number) and not condition.value:
                return None
        if self.loop_mode:
            if isinstance(node, (c_ast.For, c_ast.While, c_ast.DoWhile)):
                return self.visit_children(node, frame, body)
            return self.eval(node, frame, body)
        # One conservative may-write traversal, not one simulated iteration.
        # All scalar reads become unknown; fresh direct address temporaries are
        # still usable. Preexisting pointer locals are killed unless `this`.
        saved = self.loop_mode
        self.loop_mode = True
        for name in frame.values:
            if name != frame.this_name:
                frame.values[name] = None
        previous = set(frame.types)
        try:
            if isinstance(node, (c_ast.For, c_ast.While, c_ast.DoWhile)):
                self.visit_children(node, frame, body)
            else:
                self.eval(node, frame, body)
        finally:
            for name in list(frame.types):
                if name not in previous:
                    del frame.types[name]
                    frame.values.pop(name, None)
            self.loop_mode = saved
        return None

    def eval(self, node, frame, body):
        if node is None:
            return None
        self.tick()
        if isinstance(node, c_ast.Compound):
            return self.block(node, frame, body)
        if isinstance(node, c_ast.StmtExpr):
            return self.eval(node.stmt, frame, body)
        if isinstance(node, c_ast.Decl):
            if node.name in frame.types:
                raise Unproved()  # no projection-name shadowing in this owner
            dtype = self.scalar_type(node.type)
            value = self.eval(node.init, frame, body)
            frame.types[node.name] = dtype
            # Exact fresh address temporaries are safe even in loop traversal.
            converted = self.convert(dtype, value)
            frame.values[node.name] = None if self.loop_mode and not isinstance(converted, Address) else converted
            return None
        if isinstance(node, c_ast.Constant):
            if node.type != 'int':
                return None
            try:
                dtype = integer_literal_type_name(node.value, self.parser.types.target_triple)
                return self.number(dtype, integer_literal_value(node.value))
            except ValueError:
                return None
        if isinstance(node, (c_ast.ID, c_ast.StructRef, c_ast.ArrayRef)):
            return self.load(self.location(node, frame, body), frame)
        if isinstance(node, c_ast.Cast):
            return self.cast(self.scalar_type(node.to_type.type), self.eval(node.expr, frame, body))
        if isinstance(node, c_ast.Assignment):
            if not self.pure_lvalue(node.lvalue):
                raise Unproved()
            address = self.location(node.lvalue, frame, body)
            value = self.eval(node.rvalue, frame, body)
            if node.op != '=':
                value = None  # no unmodeled read/modify arithmetic facts
            self.store(address, value, frame)
            return value
        if isinstance(node, c_ast.FuncCall):
            return self.call(node, frame, body)
        if isinstance(node, c_ast.UnaryOp):
            if node.op == '&':
                return self.location(node.expr, frame, body)
            if node.op == '*':
                return self.load(self.location(node, frame, body), frame)
            if node.op in ('++', '--', 'p++', 'p--'):
                address = self.location(node.expr, frame, body)
                self.store(address, None, frame)
                return None
            value = self.eval(node.expr, frame, body)
            if isinstance(value, Number) and node.op == '!':
                return Number('int', int(not value.value))
            if isinstance(value, Number) and node.op in ('+', '-'):
                dtype = self.parser.types.promote(value.dtype)
                value = self.convert(dtype, value)
                return self.number(dtype, value.value if node.op == '+' else -value.value)
            return None
        if isinstance(node, c_ast.BinaryOp):
            if not self.pure(node.left) or not self.pure(node.right):
                raise Unproved()
            left = self.eval(node.left, frame, body)
            if node.op in ('&&', '||'):
                if isinstance(left, Number) and bool(left.value) == (node.op == '||'):
                    return Number('int', int(bool(left.value)))
                if not isinstance(left, Number):
                    # Unknown short-circuit arm must not be simulated as taken.
                    self.scan_loop(node.right, frame, body)
                    return None
            right = self.eval(node.right, frame, body)
            if not isinstance(left, Number) or not isinstance(right, Number):
                return None
            dtype = self.parser.types.common(left.dtype, right.dtype)
            a = self.convert(dtype, left).value
            b = self.convert(dtype, right).value
            if node.op in ('+', '-'):
                return self.number(dtype, a+b if node.op == '+' else a-b)
            if node.op == '>': return Number('int', int(a>b))
            if node.op == '>=': return Number('int', int(a>=b))
            if node.op == '<': return Number('int', int(a<b))
            if node.op == '<=': return Number('int', int(a<=b))
            if node.op == '==': return Number('int', int(a==b))
            if node.op == '!=': return Number('int', int(a!=b))
            if node.op == '&&': return Number('int', int(bool(a) and bool(b)))
            if node.op == '||': return Number('int', int(bool(a) or bool(b)))
            return None
        if isinstance(node, c_ast.If):
            cond = self.eval(node.cond, frame, body)
            if isinstance(cond, Number) and not self.loop_mode:
                return self.eval(node.iftrue if cond.value else node.iffalse, frame, body)
            # Both possible arms are visited in may-write mode; no possible
            # call is treated as dead based on an unknown condition.
            self.scan_loop(node.iftrue, frame, body)
            self.scan_loop(node.iffalse, frame, body)
            return None
        if isinstance(node, (c_ast.For, c_ast.While, c_ast.DoWhile)):
            return self.scan_loop(node, frame, body)
        if isinstance(node, (c_ast.DeclList, c_ast.ExprList)):
            return self.visit_children(node, frame, body)
        if isinstance(node, (c_ast.EmptyStatement, c_ast.Break, c_ast.Continue)):
            return None
        # A return or goto needs exact control-flow termination, not a scan of
        # following unreachable statements. Restrict this new owner to bodies
        # without such transfers until they have a dedicated proof model.
        if isinstance(node, (c_ast.Return, c_ast.Goto, c_ast.Switch, c_ast.Label, c_ast.TernaryOp)):
            raise Unproved()
        return self.unknown(node, frame, body)
