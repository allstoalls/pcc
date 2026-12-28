"""Statement, scope and call semantics with deterministic per-call state."""


def if_chain(count: int) -> int:
    total = 0
    for i in range(count):
        key = i % 4
        if key == 0:
            total += i + 1
        elif key == 1:
            total += 2 * i + 3
        elif key == 2:
            total += i - 2
        else:
            total += 5 - i
    return total


def for_else(count: int) -> int:
    total = 0
    for i in range(count):
        wanted = i % 4
        for j in range(3):
            if j == wanted:
                total += i + j
                break
        else:
            total += 2 * i + 1
    return total


def while_else(count: int) -> int:
    total = 0
    for i in range(count):
        remaining = i % 4
        while remaining:
            if remaining == 3:
                total += i
                break
            total += 1
            remaining -= 1
        else:
            total += 2
    return total


def continue_loop(count: int) -> int:
    total = 0
    for i in range(count):
        if i % 3 == 0:
            continue
        total += i + 1
    return total


def match_alternatives(count: int) -> int:
    total = 0
    for i in range(count):
        match i % 4:
            case 0 | 2:
                total += i + 2
            case 1:
                total += 3
            case _:
                total += i - 1
    return total


def _odd_value(i):
    if i & 1:
        return i + 1


def implicit_return(count: int) -> int:
    total = 0
    for i in range(count):
        value = _odd_value(i)
        if value is None:
            total += 3
        else:
            total += value
    return total


_counter = 17


def global_state(count: int) -> int:
    global _counter
    previous = _counter
    total = 0
    _counter = 0
    try:
        for _ in range(count):
            _counter += 2
            total += _counter
    finally:
        _counter = previous
    return total


def nonlocal_state(count: int) -> int:
    current = 0

    def step(delta):
        nonlocal current
        current += delta
        return current

    total = 0
    for i in range(count):
        total += step(1 + i % 2)
    return total


def delete_local(count: int) -> int:
    total = 0
    for i in range(count):
        value = i + 1
        if i & 1:
            del value
        try:
            total += value
        except UnboundLocalError:
            total += 5
    return total


def _advance(value, delta, /):
    return value + delta


def positional_only(count: int) -> int:
    total = 0
    for i in range(count):
        total += _advance(i, 3)
    return total


def _scale(value, *, scale=3, offset=1):
    return value * scale + offset


def defaults(count: int) -> int:
    total = 0
    for i in range(count):
        total += _scale(i)
    return total


def keyword_only(count: int) -> int:
    total = 0
    for i in range(count):
        total += _scale(i, offset=5, scale=2)
    return total


def _tail(value, *extra):
    return value + extra[0] * extra[1]


def variadic(count: int) -> int:
    total = 0
    for i in range(count):
        total += _tail(i, 2, 4)
    return total


def _options(value, **options):
    return value + options["step"] * options["factor"]


def keyword_rest(count: int) -> int:
    total = 0
    for i in range(count):
        total += _options(i, step=3, factor=2)
    return total


def binding_error(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            _advance(i, delta=2)
        except TypeError:
            total += i + 1
    return total


def _digit_sum(value):
    if value < 10:
        return value
    return value % 10 + _digit_sum(value // 10)


def recursive_digits(count: int) -> int:
    total = 0
    for i in range(count):
        total += _digit_sum(i % 1000)
    return total


def _capture(value):
    def read():
        return value

    value += 1
    return read


def closure_escape(count: int) -> int:
    total = 0
    for i in range(count):
        read = _capture(i)
        total += read()
    return total


def lambda_default(count: int) -> int:
    total = 0
    for i in range(count):
        read = lambda value=i: value * 2 + 1
        total += read()
    return total


def _twice(function):
    def wrapped(value):
        return 2 * function(value)

    return wrapped


@_twice
def _shift(value):
    return value + 1


def decorated(count: int) -> int:
    total = 0
    for i in range(count):
        total += _shift(i)
    return total


def try_else(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            value = 42 // (i % 4)
        except ZeroDivisionError:
            total += 3
        else:
            total += value
    return total


def reraise(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            try:
                raise LookupError(i)
            except LookupError:
                raise
        except LookupError as error:
            total += error.args[0] + 1
    return total


def explicit_cause(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            try:
                raise ValueError(i)
            except ValueError as cause:
                raise RuntimeError("conversion failed") from cause
        except RuntimeError as error:
            total += error.__cause__.args[0] + 2
    return total


def _take(value, seen):
    try:
        return value + 1
    finally:
        seen[0] += 1


def return_finally(count: int) -> int:
    total = 0
    seen = [0]
    for i in range(count):
        total += _take(i, seen)
    return total + seen[0]


def assertion(count: int) -> int:
    total = 0
    for i in range(count):
        try:
            assert i & 1, i + 2
        except AssertionError as error:
            total += error.args[0]
        else:
            total += 1
    return total


CASES = {
    "core.control.if-elif": (if_chain, 1568),
    "core.control.for-else": (for_else, 2608),
    "core.control.while-else": (while_else, 672),
    "core.control.continue": (continue_loop, 1365),
    "core.control.match-or": (match_alternatives, 1616),
    "core.control.implicit-return": (implicit_return, 1152),
    "core.scope.global": (global_state, 4160),
    "core.scope.nonlocal": (nonlocal_state, 3104),
    "core.scope.delete-local": (delete_local, 1184),
    "core.call.positional-only": (positional_only, 2208),
    "core.call.defaults": (defaults, 6112),
    "core.call.keyword-only": (keyword_only, 4352),
    "core.call.varargs": (variadic, 2528),
    "core.call.varkw": (keyword_rest, 2400),
    "core.call.binding-error": (binding_error, 2080),
    "core.call.recursion": (recursive_digits, 450),
    "core.closure.escaped-cell": (closure_escape, 2080),
    "core.closure.lambda-default": (lambda_default, 4096),
    "core.call.decorated": (decorated, 4160),
    "core.exception.else": (try_else, 1280),
    "core.exception.reraise": (reraise, 2080),
    "core.exception.explicit-cause": (explicit_cause, 2144),
    "core.exception.return-finally": (return_finally, 2144),
    "core.exception.assertion": (assertion, 1088),
}
