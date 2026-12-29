"""Owned program output to a file descriptor, shared by source frontends.

Writes every byte (retrying EINTR) and formats 64-bit integers as decimal.
Linux and wasm64 use raw system calls. Apple arm64 uses libSystem (`write`,
`__error`, `_exit`) and Windows the owned runtime's `pcc_win_*` functions, as
neither system has a stable system-call ABI. No buffering, locking or
signal policy is implemented here; each frontend's startup owns that.
"""
from pcc.ir.compat import ir
from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple, is_x86_64_windows_triple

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
        self.windows = is_x86_64_windows_triple(module.triple)
        machine = module.triple.split('-', 1)[0]
        arm = machine in ('aarch64', 'arm64')
        self.write_number = 64 if arm else 1
        self.read_number = 63 if arm else 0
        self.open_number = 56 if arm else 257
        self.close_number = 57 if arm else 3
        self.seek_number = 62 if arm else 8
        self.exit_number = 94 if arm else 231
        self._write = None
        self._integer = None

    def external(self, name, result, parameters):
        """The declaration of a function that the platform's libraries define."""
        existing = self.module.globals.get(name)
        if existing is not None:
            return existing
        return ir.Function(self.module, ir.FunctionType(result, parameters), name)

    def _call(self, builder, name, number, arguments):
        """A service with 64-bit arguments that returns a system's negated error number, as Linux calls do."""
        if self.windows:
            return builder.call(self.external(name, I64, [argument.type for argument in arguments]), arguments)
        arguments = [builder.ptrtoint(argument, I64) if isinstance(argument.type, ir.PointerType) else argument
                     for argument in arguments]
        return builder.syscall6(_number(number), *arguments, *[_number(0) for _ in range(6 - len(arguments))])

    def exit(self, builder, status):
        """End the process. `status` is a number or a value of 32 bits."""
        if self.darwin or self.windows:
            status = ir.Constant(I32, status) if isinstance(status, int) else status
            builder.call(self.external('_exit', ir.VoidType(), [I32]), [status])
        else:
            status = _number(status) if isinstance(status, int) else builder.sext(status, I64)
            builder.syscall6(_number(self.exit_number), status, *[_number(0) for _ in range(5)])
        builder.unreachable()

    def read(self, builder, descriptor, address, count):
        """The number of bytes read, 0 at the end, negative after an error. The descriptor has 32 bits."""
        if self.darwin:
            read = self.external('read', I64, [I32, I8.as_pointer(), I64])
            return builder.call(read, [descriptor, address, count])
        return self._call(builder, 'pcc_win_read', self.read_number, [builder.sext(descriptor, I64), address, count])

    def write(self, builder, descriptor, address, count):
        """Write once. The number of bytes written, negative after an error."""
        if self.darwin:
            write = self.external('write', I64, [I32, I8.as_pointer(), I64])
            return builder.call(write, [descriptor, address, count])
        return self._call(builder, 'pcc_win_write', self.write_number, [builder.sext(descriptor, I64), address, count])

    def seek(self, builder, descriptor, offset, start):
        """Move the place in a file, from its start (0), the place (1) or its end (2). The new place, negative after an error."""
        if self.darwin:
            seek = self.external('lseek', I64, [I32, I64, I32])
            return builder.call(seek, [descriptor, offset, builder.trunc(start, I32)])
        return self._call(builder, 'pcc_win_seek_file', self.seek_number, [builder.sext(descriptor, I64), offset, start])

    def outcome(self, builder, result):
        """The 64-bit result of one of these calls, with the system's number of an error negated."""
        if not self.darwin:
            return result
        code = builder.load(builder.call(self.external('__error', I32.as_pointer(), []), []))
        return builder.select(builder.icmp_signed('<', result, _number(0)), builder.sub(_number(0), builder.sext(code, I64)), result)

    def open(self, builder, path, purpose):
        """Open the file of a path that ends with a zero byte, for `input`, `output`, `append` or `update`.

        Returns a descriptor of 32 bits, negative after an error. `update` creates no file, nor does Darwin's `append`.
        """
        if self.darwin:
            if purpose == 'output':
                return builder.call(self.external('creat', I32, [I8.as_pointer(), I32]), [path, ir.Constant(I32, 0o666)])
            flags = ir.Constant(I32, {'input': 0, 'append': 9, 'update': 2}[purpose])
            return builder.call(self.external('open', I32, [I8.as_pointer(), I32]), [path, flags])
        if self.windows:  # The access: read, write or both. The disposition: an existing, a new or any file.
            access, disposition = {'input': (0, 0), 'output': (1, 1), 'append': (1, 2), 'update': (2, 0)}[purpose]
            return builder.trunc(self._call(builder, 'pcc_win_open_file', None, [
                path, _number(access), _number(disposition)]), I32)
        flags = {'input': 0, 'output': 577, 'append': 1089, 'update': 2}[purpose]
        return builder.trunc(builder.syscall6(
            _number(self.open_number), _number(-100), builder.ptrtoint(path, I64), _number(flags), _number(0o666),
            _number(0), _number(0)), I32)

    def close(self, builder, descriptor):
        if self.darwin:
            return builder.call(self.external('close', I32, [I32]), [descriptor])
        return self._call(builder, 'pcc_win_close', self.close_number, [builder.sext(descriptor, I64)])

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
            written = b.call(self.external('write', I64, [I32, I8.as_pointer(), I64]), [f.args[0], address, count])
        else:
            written = self.write(b, f.args[0], address, count)
        b.cbranch(b.icmp_signed('>', written, _number(0)), advance, failed)
        b.position_at_end(advance)
        b.store(b.gep(address, [written]), pointer)
        b.store(b.sub(count, written), remaining)
        b.branch(test)
        b.position_at_end(failed)
        if self.darwin:
            code = b.load(b.call(self.external('__error', I32.as_pointer(), []), []))
            interrupted = b.and_(b.icmp_signed('<', written, _number(0)), b.icmp_signed('==', code, ir.Constant(I32, EINTR)))
        else:
            interrupted = b.icmp_signed('==', written, _number(-EINTR))
        b.cbranch(interrupted, test, retry)
        b.position_at_end(retry)
        if self.failure_status is None:
            b.branch(done)
        else:
            self.exit(b, self.failure_status)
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
