"""asyncio streams never block the event loop on connect, write or idle reads.

CPython contract (asyncio selector event loop and streams):
- ``open_connection`` connects without blocking the loop;
- ``StreamWriter.write`` queues what the socket does not accept, and
  ``drain`` waits above the high-water mark until the low-water mark;
- ``close`` flushes queued bytes before closing the socket;
- an idle wait blocks on readiness until the next timer instead of spinning,
  also while a server is listening.

Every program is compiled natively and its output compared with CPython's.
The previous native loop blocked the whole thread in a full-buffer send, so a
writer and a slow reader in one loop deadlocked, and it woke every millisecond
while a reader waited.
"""

import os
import subprocess
import sys
import time

from pcc.frontends.python.pipeline import compile_python
from scripts.verify_nolibpython import check_native_linkage


def _native_program(source, runtime_archive):
    binary = source.with_suffix(".exe" if os.name == "nt" else "")
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(runtime_archive))
    libraries = check_native_linkage(binary)
    if os.name == "nt":
        assert "ws2_32.dll" in [name.lower() for name in libraries]
    return binary


def _compile_and_compare(tmp_path, runtime_archive, name, program):
    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = _native_program(source, runtime_archive)
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected.stdout


def test_native_listener_arms_the_platform_waitset(tmp_path, pcc_runtime_archive):
    # A successful ping alone would also pass on the millisecond fallback.
    source = tmp_path / "asyncio_ready.py"
    source.write_text('''
import asyncio

async def main():
    loop = asyncio.get_running_loop()
    ended = loop.create_future()

    async def handle(reader, writer):
        assert await reader.readexactly(4) == b"ping"
        await asyncio.sleep(0.4)
        assert len(loop._armed) >= 1
        writer.write(b"pong")
        await writer.drain()
        writer.close()
        await writer.wait_closed()
        ended.set_result(True)

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"ping")
    await writer.drain()
    data = await asyncio.wait_for(reader.readexactly(4), 3.0)
    assert data == b"pong"
    await ended
    writer.close()
    await writer.wait_closed()
    server.close()
    print("PASS", asyncio.io_waitset_backend(), data)

asyncio.run(main())
''', encoding="utf-8")
    binary = _native_program(source, pcc_runtime_archive)
    expected = {"darwin": "kqueue", "linux": "epoll", "win32": "wsapoll"}[sys.platform]
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
    assert (run.returncode, run.stdout, run.stderr) == (0, f"PASS {expected} b'pong'\n", "")


def test_writer_backpressure_lets_a_slow_reader_in_the_same_loop_run(
        tmp_path, pcc_runtime_archive):
    _compile_and_compare(tmp_path, pcc_runtime_archive, "asyncio_backpressure", '''
import asyncio
import hashlib

CHUNK = bytes(range(256)) * 256
COUNT = 256


async def main():
    finished = asyncio.get_event_loop().create_future()

    async def handle(reader, writer):
        total = 0
        digest = hashlib.sha256()
        while True:
            data = await reader.read(65536)
            if not data:
                break
            total += len(data)
            digest.update(data)
            await asyncio.sleep(0.001)
        writer.close()
        if not finished.done():
            finished.set_result((total, digest.hexdigest()))

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    ticks = [0]
    stop = [False]

    async def ticker():
        while not stop[0]:
            ticks[0] += 1
            await asyncio.sleep(0.001)

    tick_task = asyncio.ensure_future(ticker())
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    peak = 0
    for _ in range(COUNT):
        writer.write(CHUNK)
        size = writer.transport.get_write_buffer_size()
        if size > peak:
            peak = size
        await writer.drain()
    writer.close()
    await writer.wait_closed()
    total, hexdigest = await asyncio.wait_for(finished, 30)
    stop[0] = True
    await tick_task
    server.close()
    expected = hashlib.sha256(CHUNK * COUNT).hexdigest()
    print("received all", total == len(CHUNK) * COUNT)
    print("digest matches", hexdigest == expected)
    print("writer queued bytes", peak > 0)
    print("other tasks ran", ticks[0] > 0)


asyncio.run(main())
''')


def test_close_flushes_queued_bytes(tmp_path, pcc_runtime_archive):
    _compile_and_compare(tmp_path, pcc_runtime_archive, "asyncio_close_flush", '''
import asyncio

SIZE = 16 << 20


async def main():
    finished = asyncio.get_event_loop().create_future()

    async def handle(reader, writer):
        total = 0
        while True:
            data = await reader.read(65536)
            if not data:
                break
            total += len(data)
        writer.close()
        if not finished.done():
            finished.set_result(total)

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"x" * SIZE)
    queued = writer.transport.get_write_buffer_size() > 0
    writer.close()
    await writer.wait_closed()
    total = await asyncio.wait_for(finished, 30)
    server.close()
    print("queued before close", queued)
    print("flushed on close", total == SIZE)


asyncio.run(main())
''')


def _context_switches(command):
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True)
    _pid, status, usage = os.wait4(process.pid, 0)
    stdout = process.stdout.read()
    stderr = process.stderr.read()
    assert os.waitstatus_to_exitcode(status) == 0, stderr
    # Darwin counts every switch in ru_nivcsw; Linux counts blocking waits in
    # ru_nvcsw. A loop that sleeps 1ms per pass switches about 1000 times/s.
    return stdout, usage.ru_nvcsw + usage.ru_nivcsw


def test_idle_read_waits_on_readiness_instead_of_spinning(tmp_path, pcc_runtime_archive):
    runtime_archive = pcc_runtime_archive
    source = tmp_path / "asyncio_idle_wait.py"
    program = '''
import asyncio


async def main():
    accepted = asyncio.get_event_loop().create_future()

    async def handle(reader, writer):
        if not accepted.done():
            accepted.set_result(None)
        await asyncio.sleep(1.0)
        writer.write(b"hello")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    await accepted
    # The server keeps listening: the idle loop waits on the listening
    # socket, the connection and the handler's timer together.
    data = await reader.readexactly(5)
    writer.close()
    server.close()
    print(data)
'''
    source.write_text(program + "\nasyncio.run(main())\n", encoding="utf-8")
    if os.name == "nt":
        # Windows lacks wait4. Count passes through the actual readiness
        # method, including unsuccessful attempts, during the same program.
        oracle = subprocess.run([sys.executable, str(source)], capture_output=True,
                                text=True, check=True, timeout=60)
        source.write_text(program + '''
from asyncio import _Loop

waits = [0, 0]

class CountedLoop(_Loop):
    def _wait_io(self, now):
        waits[0] += 1
        used = super()._wait_io(now)
        if used:
            waits[1] += 1
        return used

asyncio.run(main(), loop_factory=CountedLoop)
assert 0 < waits[1] <= waits[0] < 300, waits
''', encoding="utf-8")
        binary = _native_program(source, runtime_archive)
        start = time.monotonic()
        run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
        assert time.monotonic() - start >= 0.98
        assert (run.returncode, run.stdout, run.stderr) == (0, oracle.stdout, "")
        return

    expected, _cpython_switches = _context_switches([sys.executable, str(source)])
    binary = _native_program(source, runtime_archive)
    stdout, switches = _context_switches([str(binary)])
    assert stdout == expected
    assert switches < 300, "native loop woke %d times during a 1s idle wait" % switches


def test_refused_connect_raises_oserror(tmp_path, pcc_runtime_archive):
    _compile_and_compare(tmp_path, pcc_runtime_archive, "asyncio_refused", '''
import asyncio


async def handle(reader, writer):
    writer.close()


async def main():
    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    server.close()
    try:
        await asyncio.open_connection("127.0.0.1", port)
    except OSError as error:
        print("refused raises OSError", isinstance(error, OSError))
    else:
        print("unexpectedly connected")


asyncio.run(main())
''')
