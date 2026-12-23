"""Landings for the exceptions of a C++ unit.

pcc.frontends.cpp marks the statements of a function with c_ast nodes:

* UnwindRegion: from here to the end of the enclosing block, an exception runs
  `cleanup`. A region that is not armed starts at its UnwindArm.
* UnwindLeave: the normal cleanup. It ends the region (and every region inside
  it) for the rest of the block that holds the UnwindLeave, then runs `stmt`.
* UnwindTry: exceptions of `body` go to `handler`, which finds the exception
  with `__builtin_pcc_exception()`.
* UnwindNext: the exception goes on to the enclosing region or handler.

A call that can throw gets the marks of pcc.backend.self_backend_unwind. With
no region around it the exception passes through the function. In a `noexcept`
function the mark of such a call terminates the program.

The code of a landing is emitted after the body of its function, once for each
sequence of active regions. A cleanup calls destructors. They have no mark
either: an exception that leaves one during unwinding terminates the program.
"""
from pcc.backend import self_backend_unwind as marks
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.ir.compat import ir_c as ir

RESUME, TERMINATE = "__pcc_cxx_resume", "__pcc_cxx_terminate"
NODES = (c_ast.UnwindRegion, c_ast.UnwindTry)


class Unwinding:
    """What the C++ frontend knows about the exceptions of a unit."""

    def __init__(self, terminating_calls, nonthrowing_functions):
        self.terminating_calls = terminating_calls  # Their exceptions end the program.
        self.nonthrowing_functions = nonthrowing_functions  # Declared `noexcept`.

    def held_functions(self, unit):
        """The functions that the AST passes must leave alone."""
        held = set(self.nonthrowing_functions)
        for item in unit.ext:
            if isinstance(item, c_ast.FuncDef) and _marked(item.body):
                held.add(item.decl.name)
        return held


def _marked(root):
    pending = [root]
    while pending:
        node = pending.pop()
        if isinstance(node, NODES):
            return True
        pending.extend([child for _name, child in node.children()])
    return False


class _Region:
    def __init__(self, cleanup, armed, env):
        self.cleanup = cleanup
        self.armed = armed
        self.env = env


class _Handler:
    armed = True

    def __init__(self):
        self.block = None  # Set when a landing needs it.


class _Function:
    def __init__(self, nonthrowing):
        self.nonthrowing = nonthrowing
        self.active = ()  # From the outermost region or handler to the innermost.
        self.regions = {}  # The current _Region of each UnwindRegion.
        self.blocks = {}  # The cleanup block of each sequence of active regions.
        self.pending = []
        self.exception = None
        self.landings = 0


class UnwindLowering:
    """The part of the C code generator that owns the marks."""

    unwinding = None  # The Unwinding of the unit; None for C.
    _unwind = None

    def begin_unwinding(self, function_name):
        if self.unwinding is not None:
            self._unwind = _Function(function_name in self.unwinding.nonthrowing_functions)

    def finish_unwinding(self):
        """Emit the cleanup blocks that the calls of this function need."""
        state = self._unwind
        if state is None:
            return
        if state.pending:
            end, env = self.builder.block, self.env
            while state.pending:
                block, chain = state.pending.pop()
                self.builder.position_at_end(block)
                if chain:
                    region = chain[-1]
                    state.active = ()
                    self.env = region.env
                    self._unwind = None  # An exception here terminates the program.
                    self.codegen(region.cleanup)
                    self._unwind = state
                    if not self.builder.block.is_terminated:
                        self.builder.branch(self._landing_block(chain[:-1]))
                else:
                    self._emit_unwind_end(state)
            self.env = env
            self.builder.position_at_end(end)
        self._unwind = None

    def _emit_unwind_end(self, state):
        name = TERMINATE if state.nonthrowing else RESUME
        function = self.module.globals.get(name)
        if function is None:
            arguments = [] if state.nonthrowing else [ir.IntType(8).as_pointer()]
            function = ir.Function(self.module, ir.FunctionType(ir.VoidType(), arguments), name=name)
        if state.nonthrowing:
            self.builder.call(function, [])
        else:
            exception = self.builder.load(state.exception)
            self._unwind_site(0)
            self.builder.call(function, [exception])
        self.builder.unreachable()

    def _landing_block(self, chain):
        """The block that continues the unwinding with these active regions."""
        state = self._unwind
        # The try statement emits its handler only if a landing leads there. A
        # cleanup block is emitted later, so it asks for the handler now.
        for entry in reversed(chain):
            if isinstance(entry, _Handler):
                if entry.block is None:
                    entry.block = self.function.append_basic_block("catch")
                break
        if chain and isinstance(chain[-1], _Handler):
            return chain[-1].block
        block = state.blocks.get(chain)
        if block is None:
            block = state.blocks[chain] = self.function.append_basic_block("cleanup")
            state.pending.append((block, chain))
        return block

    def _unwind_chain(self):
        """The active regions, or () if an exception does nothing in this function."""
        state = self._unwind
        chain = tuple([entry for entry in state.active if entry.armed])
        if state.nonthrowing and not any([isinstance(entry, _Handler) for entry in chain]):
            return ()
        return chain

    def _unwind_site(self, number):
        i32 = ir.IntType(32)
        site = self._get_or_declare_intrinsic(marks.SITE, ir.VoidType(), [i32])
        self.builder.call(site, [ir.Constant(i32, number)])

    def emit_call(self, node, function, arguments, name=""):
        """Call `function`, with the marks of a call that can throw."""
        state = self._unwind
        if (state is None or isinstance(function, ir.Function)
                and function.name in self.unwinding.nonthrowing_functions):
            return self.builder.call(function, arguments, name)
        chain = self._unwind_chain()
        terminates = node is not None and node in self.unwinding.terminating_calls
        if not chain or terminates:
            self._unwind_site(-1 if terminates or state.nonthrowing else 0)
            return self.builder.call(function, arguments, name)
        pointer = ir.IntType(8).as_pointer()
        if state.exception is None:
            state.exception = self._alloca_in_entry(pointer, "pcc.exception")
        state.landings += 1
        self._unwind_site(state.landings)
        result = self.builder.call(function, arguments, name)
        landing = self._get_or_declare_intrinsic(marks.LANDING, pointer, [ir.IntType(32)])
        exception = self.builder.call(landing, [ir.Constant(ir.IntType(32), state.landings)], "exception")
        thrown = self.function.append_basic_block("landing")
        after = self.function.append_basic_block("call.done")
        self.builder.cbranch(self.builder.icmp_unsigned("!=", exception, ir.Constant(pointer, None)), thrown, after)
        self.builder.position_at_end(thrown)
        self.builder.store(exception, state.exception)
        self.builder.branch(self._landing_block(chain))
        self.builder.position_at_end(after)
        return result

    def codegen_UnwindRegion(self, node):
        state = self._unwind
        if state is not None:
            region = _Region(node.cleanup, node.armed, self.env)
            state.regions[node] = region
            state.active += (region,)
        return None, None

    def codegen_UnwindArm(self, node):
        if self._unwind is not None:
            self._unwind.regions[node.region].armed = True
        return None, None

    def codegen_UnwindLeave(self, node):
        state = self._unwind
        if state is not None:
            region = state.regions[node.region]
            if region not in state.active:
                raise CodegenError("a cleanup leaves a region that is not active")
            state.active = state.active[:state.active.index(region)]
        if node.stmt is not None:
            self.codegen(node.stmt)
        return None, None

    def codegen_UnwindTry(self, node):
        state = self._unwind
        if state is None:
            return self.codegen(node.body)  # No exception exists here.
        handler, active = _Handler(), state.active
        state.active += (handler,)
        self.codegen(node.body)
        state.active = active
        done = self.function.append_basic_block("try.done")
        if not self.builder.block.is_terminated:
            self.builder.branch(done)
        if handler.block is not None:
            self.builder.position_at_end(handler.block)
            self.codegen(node.handler)
            if not self.builder.block.is_terminated:
                self.builder.branch(done)
        self.builder.position_at_end(done)
        return None, None

    def codegen_UnwindNext(self, node):
        if self._unwind is not None:
            self.builder.branch(self._landing_block(self._unwind_chain()))
        return None, None

    def codegen_unwind_builtin(self, callee, node):
        """`__builtin_pcc_exception`, and the operations of the unwinder itself."""
        pointer = ir.IntType(8).as_pointer()
        if callee == "__builtin_pcc_exception":
            state = self._unwind
            if state is None or state.exception is None:
                raise CodegenError("no exception reaches this handler")
            return self.builder.load(state.exception), None
        if callee == "__builtin_pcc_frame":
            frame = self._get_or_declare_intrinsic("llvm.frameaddress.p0", pointer, [ir.IntType(32)])
            return self.builder.call(frame, [ir.Constant(ir.IntType(32), 0)], "frame"), None
        enter = self._get_or_declare_intrinsic(marks.ENTER, ir.VoidType(), [pointer] * 3)
        arguments = [self._implicit_convert(self.codegen(argument)[0], pointer) for argument in node.args.exprs]
        self.builder.call(enter, arguments)
        self.builder.unreachable()
        self.builder.position_at_end(self.function.append_basic_block("after_unwind"))
        return ir.Constant(ir.IntType(64), 0), None
