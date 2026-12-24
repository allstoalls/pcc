"""TLS streams.

The TLS provider of pcc's ssl module reads and writes the connected socket
itself. One transport therefore does what CPython's SSLProtocol and its
application transport do together; see ../asyncio.README.md.
"""

import ssl

from . import constants
from . import protocols
from . import selector_events
from ._reports import logger

# What the provider waits for, as its steps return it.
_WANT_READ = 1
_WANT_WRITE = 2


class SSLProtocol:
    """CPython's TLS layer over any transport, which has no provider here."""

    def __init__(self, *args, **kwargs):
        raise NotImplementedError('native TLS needs a connected TCP socket')


def _timeout(name, value, default):
    if value is None:
        return default
    if value <= 0:
        raise ValueError(f"{name} should be a positive number, got {value}")
    return value


class TLSTransport(selector_events._SelectorTransport):

    def __init__(self, loop, sock, protocol, sslcontext, waiter=None,
                 server_side=False, server_hostname=None, *,
                 extra=None, server=None, ssl_handshake_timeout=None,
                 ssl_shutdown_timeout=None, call_connection_made=True,
                 context=None):
        handshake_timeout = _timeout('ssl_handshake_timeout', ssl_handshake_timeout,
                                     constants.SSL_HANDSHAKE_TIMEOUT)
        self._shutdown_timeout = _timeout('ssl_shutdown_timeout', ssl_shutdown_timeout,
                                          constants.SSL_SHUTDOWN_TIMEOUT)
        if sslcontext is None:
            if server_side:
                raise ValueError('Server side SSL needs a valid SSLContext')
            sslcontext = ssl.create_default_context()
        # First: when it fails, the socket still belongs to the caller.
        if server_side:
            self._session = sslcontext._accept_tls(sock.fileno())
        else:
            self._session = sslcontext._start_tls(sock.fileno(), server_hostname)
        super().__init__(loop, sock, protocol, extra, server, context)
        self._extra['sslcontext'] = sslcontext
        self._call_connection_made = call_connection_made
        self._protocol_connected = not call_connection_made
        self._waiter = waiter
        self._handshaking = True
        self._read_pending = False
        self._eof_reported = False
        # The peer closed the socket without a word.
        self._peer_gone = False
        self._late_writes = 0
        # The part of the first buffer that the session has taken.
        self._offset = 0
        # A session's read or write can need the socket to be readable or
        # writable: what the handshake or the next read waits for, and what
        # the next write or the shutdown waits for.
        self._read_want = 0
        self._write_want = 0
        self._timer = loop.call_later(handshake_timeout, self._handshake_expired,
                                      handshake_timeout)
        self._call_soon(self._handshake)

    def _watch(self):
        wants = self._write_want
        if self._handshaking or self.is_reading():
            wants |= self._read_want
        fd = self._sock_fd
        loop = self._loop
        if not wants & _WANT_READ:
            loop._remove_reader(fd)
        elif fd not in loop._readers:
            loop._add_reader(fd, self._ready, _WANT_READ, context=self._context)
        if not wants & _WANT_WRITE:
            loop._remove_writer(fd)
        elif fd not in loop._writers:
            loop._add_writer(fd, self._ready, _WANT_WRITE, context=self._context)

    def _ready(self, event):
        if self._write_want == event:
            self._write_want = 0
            if self._buffer:
                self._write_ready()
            elif self._closing:
                self._shut_down()
        if self._read_want == event and not self._conn_lost:
            self._read_want = 0
            if self._handshaking:
                self._handshake()
            else:
                self._read_ready()
        if not self._conn_lost:
            self._watch()

    def _handshake(self):
        if self._conn_lost:
            return
        try:
            self._read_want = self._session.handshake()
        except (SystemExit, KeyboardInterrupt):
            raise
        except BaseException as exc:
            if isinstance(exc, ssl.SSLEOFError):
                exc = ConnectionResetError()
            self._fatal_error(exc, 'SSL handshake failed')
            self._wakeup_waiter(exc)
            return
        if self._read_want:
            self._watch()
            return
        self._handshaking = False
        self._timer.cancel()
        self._timer = None
        if self._call_connection_made:
            self._protocol_connected = True
            self._protocol.connection_made(self)
        self._wakeup_waiter()
        if not self._conn_lost:
            if self._buffer:
                self._write_ready()
            self._read_soon()

    def _handshake_expired(self, timeout):
        exc = ConnectionAbortedError(
            f"SSL handshake is taking longer than "
            f"{timeout} seconds: "
            f"aborting the connection")
        self._force_close(exc)
        self._wakeup_waiter(exc)

    def _wakeup_waiter(self, exc=None):
        waiter = self._waiter
        self._waiter = None
        if waiter is not None and not waiter.cancelled():
            if exc is not None:
                waiter.set_exception(exc)
            else:
                waiter.set_result(None)

    def is_reading(self):
        return not self._handshaking and super().is_reading()

    def _read_soon(self):
        # The session may hold data that the socket no longer reports.
        if not self._read_pending:
            self._read_pending = True
            self._call_soon(self._read_next)

    def _read_next(self):
        self._read_pending = False
        if not self._read_want:
            self._read_ready()

    def _read_ready(self):
        if self._conn_lost or not self.is_reading():
            return
        chunks = []
        size = 0
        ended = False
        try:
            while size < self.max_size:
                try:
                    self._read_want, data = self._session.read(self.max_size)
                except ssl.SSLEOFError:
                    self._peer_gone = ended = True
                    break
                if self._read_want:
                    break
                if not data:
                    ended = True
                    break
                chunks.append(data)
                size += len(data)
            if chunks:
                data = chunks[0] if len(chunks) == 1 else b''.join(chunks)
                if isinstance(self._protocol, protocols.BufferedProtocol):
                    protocols._feed_data_to_buffered_proto(self._protocol, data)
                else:
                    self._protocol.data_received(data)
        except Exception as exc:
            self._fatal_error(exc, 'Fatal error on SSL protocol')
            return
        if ended:
            self._report_eof()
            self.close()
        elif self._conn_lost:
            return
        elif self._read_want:
            self._watch()
        else:
            self._read_soon()

    def _report_eof(self):
        if self._eof_reported or not self._protocol_connected:
            return
        self._eof_reported = True
        try:
            if self._protocol.eof_received():
                logger.warning('returning true from eof_received() '
                               'has no effect when using ssl')
        except (SystemExit, KeyboardInterrupt):
            raise
        except BaseException as exc:
            self._fatal_error(exc, 'Error calling eof_received()')

    def pause_reading(self):
        if self.is_reading():
            self._paused = True
            self._watch()

    def resume_reading(self):
        if self._closing or not self._paused:
            return
        self._paused = False
        if self._read_want:
            self._watch()
        else:
            self._read_soon()

    def write(self, data):
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError(f"data: expecting a bytes-like instance, "
                            f"got {type(data).__name__}")
        if not data:
            return
        if self._closing:
            if self._late_writes >= constants.LOG_THRESHOLD_FOR_CONNLOST_WRITES:
                logger.warning('SSL connection is closed')
            self._late_writes += 1
            return
        # A write that waits is repeated with the same bytes.
        self._buffer.append(bytes(data))
        self._buffer_size += len(data)
        if not self._handshaking and not self._write_want:
            self._write_ready()
        if not self._conn_lost:
            self._maybe_pause_protocol()

    def _write_ready(self):
        try:
            while self._buffer:
                data = self._buffer[0]
                self._write_want, count = self._session.write(data, self._offset)
                if self._write_want:
                    break
                self._offset += count
                self._buffer_size -= count
                if self._offset == len(data):
                    self._offset = 0
                    del self._buffer[0]
        except (SystemExit, KeyboardInterrupt):
            raise
        except BaseException as exc:
            self._fatal_error(exc, 'Fatal error on SSL protocol')
            return
        self._maybe_resume_protocol()  # May append to buffer.
        if self._closing and not self._buffer:
            self._shut_down()
        elif not self._conn_lost:
            self._watch()

    def can_write_eof(self):
        return False

    def write_eof(self):
        raise NotImplementedError

    def close(self):
        if self._closing:
            return
        if self._handshaking:
            self._force_close(None)
            return
        self._closing = True
        self._timer = self._loop.call_later(self._shutdown_timeout,
                                            self._shutdown_expired)
        if self._buffer:
            self._watch()
        else:
            self._shut_down()

    def _shut_down(self):
        # Tell the peer, and wait for its answer.
        if self._conn_lost:
            return
        want = 0
        try:
            if not self._peer_gone:
                want = self._session.shutdown()
        except ssl.SSLEOFError:
            pass
        except OSError as exc:
            self._force_close(exc)
            return
        if want == _WANT_READ or want == _WANT_WRITE:
            self._write_want = want
            self._watch()
        else:
            self._report_eof()
            self._force_close(None)

    def _shutdown_expired(self):
        self._force_close(TimeoutError('SSL shutdown timed out'))

    def _force_close(self, exc):
        if self._conn_lost:
            return
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._closing = True
        self._buffer.clear()
        self._buffer_size = 0
        self._read_want = self._write_want = 0
        self._loop._remove_reader(self._sock_fd)
        self._loop._remove_writer(self._sock_fd)
        self._conn_lost += 1
        self._call_soon(self._call_connection_lost, exc)

    def _call_connection_lost(self, exc):
        self._session.close()
        self._wakeup_waiter(exc or ConnectionResetError('Connection lost'))
        super()._call_connection_lost(exc)
