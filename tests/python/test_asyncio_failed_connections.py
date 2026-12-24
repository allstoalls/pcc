"""A stream server closes the connection of a callback that fails or is cancelled.

The loop reports the error and keeps running. Before, a failed callback left
its client waiting forever, and an error in a loop callback ended the loop.
"""

import asyncio
import subprocess
import sys

import pytest

from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime
from tests.python.test_native_asyncio_taskgroup import model


PROGRAM = '''
import asyncio
import io
import sys

async def exchange(handler):
    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"x")
    received = await asyncio.wait_for(reader.read(), 5)
    writer.close()
    server.close()
    return received

async def main():
    loop = asyncio.get_running_loop()
    reports = []

    def record(loop, context):
        reports.append((context["message"], type(context["exception"]).__name__))

    loop.set_exception_handler(record)

    async def fails(reader, writer):
        await reader.readexactly(1)
        writer.write(b"partial")
        raise ValueError("handler")

    async def cancelled(reader, writer):
        await reader.readexactly(1)
        writer.write(b"stopped")
        asyncio.current_task().cancel()
        await asyncio.sleep(0)

    async def returns(reader, writer):
        await reader.readexactly(1)
        writer.write(b"complete")
        writer.close()

    for handler in (fails, cancelled, returns):
        print(await exchange(handler), reports)
        reports.clear()

    def broken():
        raise KeyError("callback")

    loop.call_soon(broken)
    await asyncio.sleep(0)
    print([name for message, name in reports])

    # The default handler reports on standard error.
    loop.set_exception_handler(None)
    loop.call_soon(broken)
    stderr, sys.stderr = sys.stderr, io.StringIO()
    try:
        await asyncio.sleep(0)
        report = sys.stderr.getvalue().splitlines()
    finally:
        sys.stderr = stderr
    print(report[0].split(" at ")[0], "/", report[-1])
    print("still running", loop.get_exception_handler())
    try:
        loop.set_exception_handler(1)
    except TypeError as error:
        print(error)

asyncio.run(main())
'''


def test_loop_reports_callback_errors_and_keeps_running(model, capsys, monkeypatch):
    # A program that has not imported logging gets the reports on stderr.
    monkeypatch.delitem(sys.modules, "logging")

    async def main():
        loop = model.get_running_loop()

        def broken():
            raise KeyError("callback")

        loop.call_soon(broken)
        await model.sleep(0)

        def failing_handler(loop, context):
            raise ValueError("handler")

        loop.set_exception_handler(failing_handler)
        loop.call_soon(broken)
        await model.sleep(0)
        return "finished"

    assert model.run(main()) == "finished"
    printed = capsys.readouterr().err
    assert "Exception in callback" in printed
    assert "KeyError: 'callback'" in printed
    assert "Unhandled error in exception handler" in printed
    assert "ValueError: handler" in printed


class _Transport:
    closed = False

    def close(self):
        self.closed = True

    def is_closing(self):
        return self.closed

    def get_extra_info(self, name, default=None):
        return default


@pytest.mark.parametrize("ending", ["error", "cancel", "return", "plain error", "plain return"])
def test_failed_callback_closes_its_connection(model, ending):
    # A writer that nobody keeps closes its connection too.
    writers = []

    async def handler(reader, writer):
        writers.append(writer)
        await model.sleep(0)
        if ending == "error":
            raise ValueError("handler")
        if ending == "cancel":
            raise model.CancelledError()

    def plain_handler(reader, writer):
        writers.append(writer)
        if ending == "plain error":
            raise ValueError("handler")

    async def main():
        loop = model.get_running_loop()
        reports = []
        loop.set_exception_handler(lambda loop, context: reports.append(context))
        reader = model.StreamReader()
        protocol = model.StreamReaderProtocol(reader, plain_handler if ending.startswith("plain") else handler)
        transport = _Transport()
        protocol.connection_made(transport)
        for _ in range(4):
            await model.sleep(0)
        closed = transport.closed
        transport.closed = True
        return closed, transport, reports

    closed, transport, reports = model.run(main())
    assert closed == (not ending.endswith("return"))
    if ending.endswith("error"):
        assert reports[0]["message"] == "Unhandled exception in client_connected_cb"
        assert str(reports[0]["exception"]) == "handler"
        assert reports[0]["transport"] is transport
    else:
        assert reports == []


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_native_connections_match_cpython(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime,
):
    oracle = subprocess.run(
        [sys.executable, "-I", "-c", PROGRAM], timeout=30, check=True,
        text=True, capture_output=True,
    )
    lane = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, oracle.stdout, tmp_path, python_program_compiler,
                         lane, explicit_owned_runtime, capfd)
