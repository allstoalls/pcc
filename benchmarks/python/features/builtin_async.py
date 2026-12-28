"""Asynchronous iteration builtins driven by one synchronous completion at a time."""

class Counter:
    def __init__(self):
        self.index = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        self.index += 1
        return self.index


def call_aiter(count: int) -> int:
    total = 0
    values = Counter()
    for i in range(count):
        total += aiter(values) is values
    return total


def call_anext(count: int) -> int:
    total = 0
    values = Counter()
    for i in range(count):
        try:
            anext(values).send(None)
        except StopIteration as stop:
            total += stop.value
    return total


CASES = {
    "core.builtin.aiter": (call_aiter, 64),
    "core.builtin.anext": (call_anext, 2080),
}
