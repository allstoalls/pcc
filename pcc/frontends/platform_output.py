"""Owned program output to a file descriptor, shared by source frontends.

Writes every byte (retrying EINTR) and formats 64-bit integers as decimal.
Linux uses raw system calls; Apple arm64 uses libSystem (`write`, `__error`,
`_exit`), as macOS has no stable system-call ABI. No buffering, locking or
signal policy is implemented here; each frontend's startup owns that.
"""
from pcc.ir.compat import ir
from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple

I1, I8, I32, I64 = ir.IntType(1), ir.IntType(8), ir.IntType(32), ir.IntType(64)
EINTR = 4


def _number(value):
    return ir.Constant(I64, value)


class PlatformOutput:
    """Writers to a file descriptor for owned program output.

    `failure_status` is the exit status after a write fails with anything but
    EINTR, or None to stop writing silently (Java's PrintStream).
    """

    def __init__(self, module, prefix, failure_status):
        self.module = module
        self.prefix = prefix
        self.failure_status = failure_status
        self.darwin = is_aarch64_darwin_triple(module.triple)
        machine = module.triple.split('-', 1)[0]
        arm = machine in ('aarch64', 'arm64')
        self.write_number = 64 if arm else 1
        self.exit_number = 94 if arm else 231
        self._write = None
        self._integer = None

    def _external(self, name, result, parameters):
        existing = self.module.globals.get(name)
        if existing is not None:
            return existing
        return ir.Function(self.module, ir.FunctionType(result, parameters), name)

    def _exit(self, builder, status):
        if self.darwin:
            builder.call(self._external('_exit', ir.VoidType(), [I32]), [ir.Constant(I32, status)])
        else:
            builder.syscall6(_number(self.exit_number), _number(status), *[_number(0) for _ in range(5)])
        builder.unreachable()

    def write_helper(self):
        """void __pcc_rust_std_write_all(i32 fd, i8* bytes, i64 length)."""
        if self._write is not None:
            return self._write
        f = ir.Function(self.module, ir.FunctionType(ir.VoidType(), [I32, I8.as_pointer(), I64]),
                        self.prefix + '_write_all')
        f.linkage = 'internal'
        self._write = f
        entry, test, body, advance, failed, retry, done = (
            f.append_basic_block(name) for name in ('entry', 'test', 'body', 'advance', 'failed', 'retry', 'done'))
        b = ir.IRBuilder(entry)
        pointer, remaining = b.alloca(I8.as_pointer()), b.alloca(I64)
        b.store(f.args[1], pointer)
        b.store(f.args[2], remaining)
        b.branch(test)
        b.position_at_end(test)
        count = b.load(remaining)
        b.cbranch(b.icmp_unsigned('>', count, _number(0)), body, done)
        b.position_at_end(body)
        address = b.load(pointer)
        if self.darwin:
            written = b.call(self._external('write', I64, [I32, I8.as_pointer(), I64]), [f.args[0], address, count])
        else:
            written = b.syscall6(_number(self.write_number), b.sext(f.args[0], I64), b.ptrtoint(address, I64),
                                 count, _number(0), _number(0), _number(0))
        b.cbranch(b.icmp_signed('>', written, _number(0)), advance, failed)
        b.position_at_end(advance)
        b.store(b.gep(address, [written]), pointer)
        b.store(b.sub(count, written), remaining)
        b.branch(test)
        b.position_at_end(failed)
        if self.darwin:
            code = b.load(b.call(self._external('__error', I32.as_pointer(), []), []))
            interrupted = b.and_(b.icmp_signed('<', written, _number(0)), b.icmp_signed('==', code, ir.Constant(I32, EINTR)))
        else:
            interrupted = b.icmp_signed('==', written, _number(-EINTR))
        b.cbranch(interrupted, test, retry)
        b.position_at_end(retry)
        if self.failure_status is None:
            b.branch(done)
        else:
            self._exit(b, self.failure_status)
        b.position_at_end(done)
        b.ret_void()
        return f

    def integer_helper(self):
        """void __pcc_rust_std_write_integer(i32 fd, i64 value, i1 signed)."""
        if self._integer is not None:
            return self._integer
        f = ir.Function(self.module, ir.FunctionType(ir.VoidType(), [I32, I64, I1]), self.prefix + '_write_integer')
        f.linkage = 'internal'
        self._integer = f
        entry, digit, sign, minus, output = (f.append_basic_block(n) for n in ('entry', 'digit', 'sign', 'minus', 'output'))
        b = ir.IRBuilder(entry)
        buffer = b.alloca(ir.ArrayType(I8, 21))
        cursor, magnitude = b.alloca(I64), b.alloca(I64)
        negative = b.and_(f.args[2], b.icmp_signed('<', f.args[1], _number(0)))
        # The unsigned two's-complement magnitude also handles i64::MIN.
        b.store(b.select(negative, b.sub(_number(0), f.args[1]), f.args[1]), magnitude)
        b.store(_number(21), cursor)
        b.branch(digit)
        b.position_at_end(digit)
        value = b.load(magnitude)
        index = b.sub(b.load(cursor), _number(1))
        b.store(index, cursor)
        b.store(b.add(b.trunc(b.urem(value, _number(10)), I8), ir.Constant(I8, 48)),
                b.gep(buffer, [_number(0), index]))
        quotient = b.udiv(value, _number(10))
        b.store(quotient, magnitude)
        b.cbranch(b.icmp_unsigned('!=', quotient, _number(0)), digit, sign)
        b.position_at_end(sign)
        b.cbranch(negative, minus, output)
        b.position_at_end(minus)
        index = b.sub(b.load(cursor), _number(1))
        b.store(index, cursor)
        b.store(ir.Constant(I8, 45), b.gep(buffer, [_number(0), index]))
        b.branch(output)
        b.position_at_end(output)
        index = b.load(cursor)
        b.call(self.write_helper(), [f.args[0], b.gep(buffer, [_number(0), index]), b.sub(_number(21), index)])
        b.ret_void()
        return f
