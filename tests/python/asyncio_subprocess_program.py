"""Child processes and pipes of asyncio; the output must equal CPython's."""

import asyncio
import os
import signal
import sys
import tempfile
from asyncio.subprocess import DEVNULL, PIPE, STDOUT


async def communicate():
    process = await asyncio.create_subprocess_exec(
        'cat', stdin=PIPE, stdout=PIPE, stderr=PIPE)
    print(type(process).__name__, process.pid > 0, process.returncode)
    print(await process.communicate(b'one\ntwo\n'), process.returncode)
    print(await process.wait())

    process = await asyncio.create_subprocess_shell(
        'echo out; echo err >&2; exit 3', stdout=PIPE, stderr=PIPE)
    print(await process.communicate(), process.returncode, process.stdin)

    process = await asyncio.create_subprocess_shell(
        'echo out; echo err >&2', stdout=PIPE, stderr=STDOUT)
    print(await process.communicate())

    # The child ends without reading its input.
    process = await asyncio.create_subprocess_exec('true', stdin=PIPE)
    print(await process.communicate(b'x' * 1000000), process.returncode)

    data = bytes(range(256)) * 8192
    process = await asyncio.create_subprocess_exec('cat', stdin=PIPE, stdout=PIPE)
    out, err = await process.communicate(data)
    print(len(out), out == data, err)


async def streams():
    process = await asyncio.create_subprocess_shell(
        'while read line; do echo "got $line"; done; echo end', stdin=PIPE, stdout=PIPE)
    for word in (b'a', b'b'):
        process.stdin.write(word + b'\n')
        await process.stdin.drain()
        print(await process.stdout.readline())
    process.stdin.close()
    await process.stdin.wait_closed()
    print(await process.stdout.read(), await process.wait())
    print(process.stdout.at_eof(), process.stderr)


async def signals():
    for action in ('terminate', 'kill', 'interrupt'):
        process = await asyncio.create_subprocess_exec('sleep', '60')
        if action == 'terminate':
            process.terminate()
        elif action == 'kill':
            process.kill()
        else:
            process.send_signal(signal.SIGINT)
        print(action, await process.wait(), process.returncode)
        # After the end these do nothing.
        try:
            process.kill()
        except ProcessLookupError:
            print('no process')


async def waiting():
    process = await asyncio.create_subprocess_exec('sleep', '60', stdout=PIPE)
    try:
        await asyncio.wait_for(process.wait(), 0.05)
    except TimeoutError:
        print('timeout', process.returncode)
    task = asyncio.create_task(process.communicate())
    await asyncio.sleep(0.02)
    task.cancel('enough')
    try:
        await task
    except asyncio.CancelledError as error:
        print('cancelled', error.args)
    process.kill()
    print(await asyncio.gather(process.wait(), process.wait()))

    async def run(number):
        child = await asyncio.create_subprocess_shell(
            f'read x; echo $((x * {number})); exit {number}', stdin=PIPE, stdout=PIPE)
        out, _ = await child.communicate(b'7\n')
        return int(out), child.returncode

    print(await asyncio.gather(*(run(number) for number in range(8))))


async def options():
    with tempfile.TemporaryDirectory() as directory:
        directory = os.path.realpath(directory)
        process = await asyncio.create_subprocess_shell(
            'pwd; echo "$ONLY,$HOME"', stdout=PIPE, cwd=directory,
            env={'ONLY': 'this', 'PATH': '/bin:/usr/bin'})
        out, _ = await process.communicate()
        print(out.decode().replace(directory, '<directory>').splitlines())

        script = os.path.join(directory, 'script')
        with open(script, 'w') as file:
            file.write('#!/bin/sh\necho "$0 $1"\n')
        for program, extra in ((script, {}), ('script', {'env': {'PATH': directory}}),
                               ('./script', {'cwd': directory})):
            for mode in (0o600, 0o700):
                os.chmod(script, mode)
                try:
                    process = await asyncio.create_subprocess_exec(
                        program, 'argument', stdout=PIPE, **extra)
                except OSError as error:
                    print(type(error).__name__, error.errno, error.filename == program)
                else:
                    out, _ = await process.communicate()
                    print(out.decode().replace(directory, '<directory>'), end='')

        log = os.path.join(directory, 'log')
        with open(log, 'wb') as file:
            process = await asyncio.create_subprocess_shell(
                'echo to the file; echo and this >&2', stdin=DEVNULL, stdout=file,
                stderr=file.fileno())
            print(await process.wait())
        with open(log, 'rb') as file:
            process = await asyncio.create_subprocess_exec(
                'cat', stdin=file, stdout=PIPE, stderr=DEVNULL)
            print(await process.communicate())

    reader, writer = os.pipe()
    process = await asyncio.create_subprocess_shell(
        f'echo hidden 2>/dev/null >&{writer}; ps -o pid= -o pgid= -p $$',
        stdout=PIPE, stderr=DEVNULL, start_new_session=True)
    out, _ = await process.communicate()
    os.close(writer)
    print(os.read(reader, 100), out.split() == [b'%d' % process.pid] * 2)
    os.close(reader)


async def failures():
    for args, extra in (
            (('no-such-program-here',), {}),
            (('/no/such/program',), {}),
            (('/',), {}),
            (('true',), {'cwd': '/no/such/directory'}),
            (('true',), {'cwd': '/dev/null'}),
            (('nul\0byte',), {}),
            (('true',), {'env': {'a=b': 'c'}}),
            (('true',), {'text': True}),
            (('true',), {'shell': True}),
            (('true',), {'bufsize': 1}),
            (('true',), {'encoding': 'utf-8'}),
            (('true',), {'stdout': STDOUT})):
        try:
            await asyncio.create_subprocess_exec(*args, **extra)
        except (OSError, ValueError) as error:
            print(type(error).__name__, error)
    try:
        await asyncio.create_subprocess_shell(['true'])
    except ValueError as error:
        print(error)


class Recorder(asyncio.SubprocessProtocol):
    def __init__(self):
        self.events = []
        self.ended = asyncio.get_running_loop().create_future()

    def connection_made(self, transport):
        self.events.append('made')
        transport.get_pipe_transport(0).write(b'input')
        transport.get_pipe_transport(0).close()

    def pipe_data_received(self, fd, data):
        self.events.append((fd, data))

    def pipe_connection_lost(self, fd, error):
        self.events.append(('lost', fd, error))

    def process_exited(self):
        self.events.append('exited')

    def connection_lost(self, error):
        self.events.append(('closed', error))
        self.ended.set_result(None)


async def protocols():
    loop = asyncio.get_running_loop()
    transport, protocol = await loop.subprocess_exec(Recorder, 'cat')
    print(transport.is_closing(), transport.get_protocol() is protocol)
    print(repr(transport).startswith('<_UnixSubprocessTransport pid='))
    await protocol.ended
    print(protocol.events[0], protocol.events[-1])
    print(sorted(protocol.events[1:-1], key=repr))
    print(transport.get_returncode(), transport.get_pipe_transport(5))
    transport.close()
    print(transport.is_closing())

    # Closing the transport ends the child.
    transport, protocol = await loop.subprocess_shell(Recorder, 'sleep 60')
    process = transport.get_extra_info('subprocess')
    transport.close()
    await protocol.ended
    print(transport.get_returncode(), process.returncode)


class Reader(asyncio.Protocol):
    def __init__(self):
        self.data = bytearray()
        self.events = []
        self.lost = asyncio.get_running_loop().create_future()

    def connection_made(self, transport):
        self.events.append('made')

    def data_received(self, data):
        self.data += data

    def eof_received(self):
        self.events.append('eof')

    def pause_writing(self):
        self.events.append('pause')

    def resume_writing(self):
        self.events.append('resume')

    def connection_lost(self, error):
        self.events.append(error)
        self.lost.set_result(None)


async def pipes():
    loop = asyncio.get_running_loop()
    read_end, write_end = os.pipe()
    source, reader = await loop.connect_read_pipe(Reader, os.fdopen(read_end, 'rb', 0))
    sink, writer = await loop.connect_write_pipe(Reader, os.fdopen(write_end, 'wb', 0))
    print(type(source).__name__, type(sink).__name__, source.is_reading(), sink.can_write_eof())
    sink.write(b'first')
    await asyncio.sleep(0.01)
    source.pause_reading()
    sink.write(b'x' * 300000)
    print(bytes(reader.data), source.is_reading(), sink.get_write_buffer_size() > 0)
    await asyncio.sleep(0.01)
    print(len(reader.data))
    source.resume_reading()
    sink.write_eof()
    await reader.lost
    await writer.lost
    print(len(reader.data), reader.events, writer.events)

    # The reader goes away.
    read_end, write_end = os.pipe()
    sink, writer = await loop.connect_write_pipe(Reader, os.fdopen(write_end, 'wb', 0))
    os.close(read_end)
    await writer.lost
    print(writer.events, sink.is_closing())
    sink.write(b'ignored')

    # A write notices it first.
    read_end, write_end = os.pipe()
    sink, writer = await loop.connect_write_pipe(Reader, os.fdopen(write_end, 'wb', 0))
    os.close(read_end)
    sink.write(b'data')
    await writer.lost
    print([type(event).__name__ for event in writer.events])

    with tempfile.TemporaryDirectory() as directory:
        with open(os.path.join(directory, 'file'), 'wb') as file:
            for connect in (loop.connect_read_pipe, loop.connect_write_pipe):
                try:
                    await connect(Reader, file)
                except ValueError as error:
                    print(error)

    # Through the stream classes.
    read_end, write_end = os.pipe()
    stream = asyncio.StreamReader()
    await loop.connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(stream), os.fdopen(read_end, 'rb', 0))
    os.write(write_end, b'line one\nline')
    print(await stream.readline())
    os.write(write_end, b' two')
    os.close(write_end)
    print(await stream.read())


async def forked():
    # The child has no running loop and can run one of its own.
    pid = os.fork()
    if pid == 0:
        code = 1
        try:
            if asyncio._get_running_loop() is None:
                code = asyncio.run(asyncio.sleep(0, 7))
        finally:
            os._exit(code)
    print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))
    print(asyncio.get_running_loop().is_running())


PARTS = {'forked': forked, 'communicate': communicate, 'streams': streams, 'signals': signals,
         'waiting': waiting, 'options': options, 'failures': failures,
         'protocols': protocols, 'pipes': pipes}


def main():
    for name in sys.argv[1:] or list(PARTS):
        print('--', name, flush=True)
        asyncio.run(PARTS[name]())


main()
