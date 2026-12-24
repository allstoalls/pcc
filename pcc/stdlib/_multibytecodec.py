"""CPython's ``_multibytecodec``: the engine under the CJK codecs.

An encoding is a ``Rules`` object. Its steps convert from a position until the
input ends or something is wrong and return ``(problem, position)``: 0 for the
end, ``TOO_FEW`` when more input could complete the sequence, or the length of
the piece that has no meaning. ``state`` is eight bytes that a stateful
encoding uses as it likes.
"""
from _codecs import lookup_error

TOO_FEW = -1
_FLUSH = 1
_RESET = 2
_MOST_CHARACTERS = 2
_MOST_BYTES = 16


class Rules:
    name = ""

    def start_encode(self, state):
        pass

    def finish_encode(self, state, out):
        """Write what returns the output to the first state."""

    def start_decode(self, state):
        pass

    def encode_step(self, state, text, at, end, out, flush):
        raise NotImplementedError

    def decode_step(self, state, data, at, end, out):
        raise NotImplementedError


def _position(answer, size, what):
    if type(answer) is not tuple or len(answer) != 2 or not isinstance(answer[1], int):
        raise TypeError(what + " error handler must return (str, int) tuple")
    place = answer[1]
    if place < 0:
        place += size
    if place < 0 or place > size:
        raise IndexError(f"position {place} from error handler out of bounds")
    return place


def _encode(rules, state, text, errors, flags):
    """The bytes for ``text`` and how much of it they stand for."""
    size = len(text)
    if size == 0 and not flags & _RESET:
        return b"", 0
    out = bytearray()
    at = 0
    failure = None
    while at < size:
        problem, at = rules.encode_step(state, text, at, size, out, flags & _FLUSH)
        if problem == 0 or (problem == TOO_FEW and not flags & _FLUSH):
            break
        if problem > 0:
            reason = "illegal multibyte sequence"
            width = problem
        else:
            reason = "incomplete multibyte sequence"
            width = at
        if errors == "ignore" or errors == "replace":
            if errors == "replace" and rules.encode_step(state, "?", 0, 1, out, 0)[0] != 0:
                out.append(63)
            at += width
        else:
            if failure is None:
                failure = UnicodeEncodeError(rules.name, text, at, at + width, reason)
            else:
                failure.start = at
                failure.end = at + width
                failure.reason = reason
            if errors == "strict":
                raise failure
            answer = lookup_error(errors)(failure)
            if type(answer) is not tuple or len(answer) != 2 or not isinstance(answer[0], (str, bytes)):
                raise TypeError("encoding error handler must return (str, int) tuple")
            if not isinstance(answer[1], int):
                raise TypeError("encoding error handler must return (str, int) tuple")
            piece = answer[0]
            if isinstance(piece, str):
                piece = _encode(rules, state, piece, "strict", _FLUSH)[0]
            out += piece
            at = _position(answer, size, "encoding")
        if problem == TOO_FEW:
            break
    if flags & _RESET:
        rules.finish_encode(state, out)
    return bytes(out), at


def _refuse_bytes(rules, data, at, problem, errors, out, failure):
    """Answer a problem while decoding: where to go on, and the exception."""
    size = len(data)
    if problem > 0:
        reason = "illegal multibyte sequence"
        width = problem
    else:
        reason = "incomplete multibyte sequence"
        width = size - at
    if errors == "replace":
        out.append("\ufffd")
    if errors == "ignore" or errors == "replace":
        return at + width, failure
    if failure is None:
        failure = UnicodeDecodeError(rules.name, data, at, at + width, reason)
    else:
        failure.start = at
        failure.end = at + width
        failure.reason = reason
    if errors == "strict":
        raise failure
    answer = lookup_error(errors)(failure)
    if type(answer) is not tuple or len(answer) != 2 or not isinstance(answer[0], str):
        raise TypeError("decoding error handler must return (str, int) tuple")
    place = _position(answer, size, "decoding")
    out.append(answer[0])
    return place, failure


def _feed(rules, state, data, errors, out):
    """Decode as far as whole sequences go."""
    at = 0
    size = len(data)
    failure = None
    while at < size:
        problem, at = rules.decode_step(state, data, at, size, out)
        if problem == 0 or problem == TOO_FEW:
            break
        at, failure = _refuse_bytes(rules, data, at, problem, errors, out, failure)
    return at, failure


def _errors_argument(name, errors):
    if not isinstance(errors, str):
        raise TypeError(f"{name}() argument 'errors' must be str or None, not {type(errors).__name__}")
    return errors


class MultibyteCodec:
    def __init__(self, rules):
        if not isinstance(rules, Rules):
            raise ValueError("argument type invalid")
        self._rules = rules

    def encode(self, input, errors=None):
        """Return the bytes for a string and how many characters they hold."""
        errors = "strict" if errors is None else _errors_argument("encode", errors)
        if not isinstance(input, str):
            input = str(input)
        rules = self._rules
        state = bytearray(8)
        rules.start_encode(state)
        return _encode(rules, state, input, errors, _FLUSH | _RESET)[0], len(input)

    def decode(self, input, errors=None):
        """Return the string for bytes and how many of them it took."""
        errors = "strict" if errors is None else _errors_argument("decode", errors)
        data = input if type(input) is bytes else bytes(memoryview(input))
        size = len(data)
        rules = self._rules
        state = bytearray(8)
        rules.start_decode(state)
        out = []
        at = 0
        failure = None
        while at < size:
            problem, at = rules.decode_step(state, data, at, size, out)
            if problem == 0:
                break
            at, failure = _refuse_bytes(rules, data, at, problem, errors, out, failure)
        return "".join(out), size


def _create_codec(rules):
    return MultibyteCodec(rules)


class _Context:
    def _prepare(self, errors):
        codec = self.codec
        if not isinstance(codec, MultibyteCodec):
            raise TypeError("codec is unexpected type")
        self._rules = codec._rules
        self._state = bytearray(8)
        self._errors = _errors_argument(type(self).__name__, errors)

    @property
    def errors(self):
        """how to treat errors"""
        return self._errors

    @errors.setter
    def errors(self, value):
        if not isinstance(value, str):
            raise TypeError("errors must be a string")
        self._errors = value

    @errors.deleter
    def errors(self):
        raise AttributeError("cannot delete attribute")


class _Encoder(_Context):
    def _start(self, errors):
        self._prepare(errors)
        self._pending = ""
        self._rules.start_encode(self._state)

    def _add(self, text, final):
        if not isinstance(text, str):
            text = str(text)
        before = self._pending
        kept = bytes(self._state)
        text = before + text
        self._pending = ""
        done = False
        try:
            data, at = _encode(self._rules, self._state, text, self._errors, _FLUSH | _RESET if final else 0)
            if len(text) - at > _MOST_CHARACTERS:
                raise UnicodeEncodeError(self._rules.name, text, at, len(text), "pending buffer overflow")
            self._pending = text[at:]
            done = True
            return data
        finally:
            if not done:
                self._pending = before
                self._state[:] = kept


class _Decoder(_Context):
    def _start(self, errors):
        self._prepare(errors)
        self._pending = b""
        self._rules.start_decode(self._state)

    def _keep(self, data, at):
        rest = data[at:]
        if len(rest) > _MOST_BYTES:
            raise UnicodeDecodeError(self._rules.name, data, 0, len(data), "pending buffer overflow")
        self._pending = rest


class MultibyteIncrementalEncoder(_Encoder):
    def __init__(self, errors="strict"):
        self._start(errors)

    def encode(self, input, final=False):
        return self._add(input, final)

    def getstate(self):
        pending = self._pending.encode()
        if len(pending) > _MOST_CHARACTERS * 4:
            raise UnicodeEncodeError(self._rules.name, self._pending, 0, len(self._pending), "pending buffer too large")
        return int.from_bytes(bytes((len(pending),)) + pending + bytes(self._state), "little")

    def setstate(self, state, /):
        if not isinstance(state, int):
            raise TypeError(f"setstate() argument must be int, not {type(state).__name__}")
        if state < 0:
            raise OverflowError("can't convert negative int to unsigned")
        try:
            data = state.to_bytes(9 + _MOST_CHARACTERS * 4, "little")
        except OverflowError:
            raise OverflowError("int too big to convert") from None
        size = data[0]
        if size > _MOST_CHARACTERS * 4:
            raise UnicodeError("pending buffer too large")
        self._pending = data[1 : 1 + size].decode()
        self._state[:] = data[1 + size : 9 + size]

    def reset(self):
        self._rules.finish_encode(self._state, bytearray())
        self._pending = ""


class MultibyteIncrementalDecoder(_Decoder):
    def __init__(self, errors="strict"):
        self._start(errors)

    def decode(self, input, final=False):
        data = input if type(input) is bytes else bytes(memoryview(input))
        before = self._pending
        data = before + data
        self._pending = b""
        out = []
        at, failure = _feed(self._rules, self._state, data, self._errors, out)
        if final and at < len(data):
            self._pending = before
            at, failure = _refuse_bytes(self._rules, data, at, TOO_FEW, self._errors, out, failure)
        self._keep(data, at)
        return "".join(out)

    def getstate(self):
        return self._pending, int.from_bytes(self._state, "little")

    def setstate(self, state, /):
        if type(state) is not tuple:
            raise TypeError(f"setstate() argument must be tuple, not {type(state).__name__}")
        if len(state) != 2 or not isinstance(state[1], int):
            raise TypeError("setstate(): illegal state argument")
        pending, number = state
        if number < 0:
            raise OverflowError("can't convert negative int to unsigned")
        try:
            data = number.to_bytes(8, "little")
        except OverflowError:
            raise OverflowError("int too big to convert") from None
        if not isinstance(pending, bytes):
            raise TypeError(f"expected bytes, {type(pending).__name__} found")
        if len(pending) > _MOST_BYTES:
            raise UnicodeDecodeError(self._rules.name, pending, 0, len(pending), "pending buffer too large")
        self._pending = pending
        self._state[:] = data

    def reset(self):
        self._rules.start_decode(self._state)
        self._pending = b""


class MultibyteStreamReader(_Decoder):
    def __init__(self, stream, errors="strict"):
        self._stream = stream
        self._start(errors)

    @property
    def stream(self):
        return self._stream

    def _take(self, method, size):
        if size is None:
            size = -1
        elif not isinstance(size, int):
            raise TypeError("arg 1 must be an integer")
        if size == 0:
            return ""
        out = []
        while True:
            read = getattr(self._stream, method)
            data = read() if size < 0 else read(size)
            if not isinstance(data, bytes):
                raise TypeError(f"stream function returned a non-bytes object ({type(data).__name__})")
            ended = not data
            data = self._pending + data
            self._pending = b""
            at, failure = _feed(self._rules, self._state, data, self._errors, out)
            if (ended or size < 0) and at < len(data):
                at, failure = _refuse_bytes(self._rules, data, at, TOO_FEW, self._errors, out, failure)
            self._keep(data, at)
            if size < 0 or not data or any(out):
                return "".join(out)
            size = 1

    def read(self, size=None, /):
        return self._take("read", size)

    def readline(self, size=None, /):
        return self._take("readline", size)

    def readlines(self, size=None, /):
        return self._take("read", size).splitlines(True)

    def reset(self):
        self._rules.start_decode(self._state)
        self._pending = b""


class MultibyteStreamWriter(_Encoder):
    def __init__(self, stream, errors="strict"):
        self._stream = stream
        self._start(errors)

    @property
    def stream(self):
        return self._stream

    def write(self, text, /):
        self._stream.write(self._add(text, False))

    def writelines(self, lines, /):
        if not hasattr(type(lines), "__getitem__") or isinstance(lines, dict):
            raise TypeError("arg must be a sequence object")
        at = 0
        while at < len(lines):
            self.write(lines[at])
            at += 1

    def reset(self):
        pending = self._pending
        self._pending = ""
        data = _encode(self._rules, self._state, pending, self._errors, _FLUSH | _RESET)[0]
        if data:
            self._stream.write(data)
