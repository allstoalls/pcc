# unittest.mock: recording, specifications, patching, properties and coroutines.
import asyncio, inspect, os, unittest
from unittest import mock
from unittest.mock import ANY, AsyncMock, DEFAULT, MagicMock, Mock, NonCallableMock, PropertyMock, call, create_autospec, mock_open, patch, seal, sentinel


def show(function, *arguments, **keywords):
    try:
        print(function(*arguments, **keywords))
    except (AssertionError, AttributeError, TypeError, ValueError, KeyError, StopIteration) as error:
        print(type(error).__name__, str(error).split(" id='")[0])


class Service:
    limit = 3

    def __init__(self, name="x"):
        self.name = name

    def fetch(self, key, *, retries=1):
        return "real", key

    @staticmethod
    def static(a, b=2):
        return a

    @property
    def size(self):
        return 5

    async def wait(self, seconds):
        return seconds


m = Mock(name="service", return_value=7)
print(m(1, two=2), m.called, m.call_count, m.call_args, m.call_args.args, m.call_args.kwargs, m.mock_calls)
m.child.method(3).other("x"); print(m.mock_calls, m.method_calls)
show(m.assert_called_once_with, 1, two=3); show(m.assert_called_with, 1); show(m.assert_not_called); show(m.assert_any_call, 9); show(m.assert_has_calls, [call(5)])
m.reset_mock(); print(m.called, m.mock_calls, repr(m).split(" id='")[0]); show(m.assert_called)
m.side_effect = [1, ValueError("second"), DEFAULT]; show(m); show(m); show(m); show(m)
m.side_effect = lambda value: value * 2; print(m(4))
show(lambda: Mock(spec=Service).missing); show(lambda: isinstance(Mock(spec=Service), Service)); show(lambda: Mock(spec=["a", "b"]).a is not None)
s = create_autospec(Service); one = s("name"); one.fetch.return_value = "fake"; print(one.fetch("k", retries=2)); show(one.fetch); show(one.fetch, 1, 2, 3); show(s.static, 1, 2, 3); one.fetch.assert_called_once_with("k", retries=2)
g = MagicMock(); g.__len__.return_value = 4; g.__getitem__.side_effect = lambda key: key; g.__enter__.return_value = "in"
print(len(g), g["key"], g + 1 is not None, bool(g), int(g), list(g), str(g).startswith("<MagicMock id="), 3 in g)
with g as inside:
    print(inside)
print([name for name, arguments, keywords in g.mock_calls][:8])
with patch("os.getcwd", return_value="/fake") as fake:
    print(os.getcwd(), fake.call_count)
print(os.getcwd() != "/fake")
with patch.object(Service, "fetch", autospec=True, return_value="patched") as fetch:
    print(Service().fetch("key"), fetch.call_args.args[1:])
print(Service().fetch("key"))
with patch.multiple(Service, limit=9, static=DEFAULT) as values:
    print(Service.limit, list(values), Service.static is values["static"])
with patch.dict(os.environ, {"MOCKED": "yes"}, clear=False):
    print(os.environ["MOCKED"])
print("MOCKED" in os.environ)
show(lambda: patch.object(Service, "absent").start())


@patch.object(Service, "limit", 8)
@patch("os.sep", new="|")
def decorated():
    return Service.limit, os.sep


print(decorated(), Service.limit, decorated.__name__)
with patch.object(Service, "size", new_callable=PropertyMock, return_value=11) as size:
    print(Service().size, size.mock_calls)
print(sentinel.thing, sentinel.thing is sentinel.thing, call(1, a=2) == call(1, a=2), call.x.y(3), ANY == object(), call(1) in [call(ANY)])
opened = mock_open(read_data="one\ntwo\n")
with patch("builtins.open", opened):
    with open("name") as file:
        print(file.read(), file.readline() == "")
    with open("name") as file:
        print(list(file))
opened.assert_called_with("name")
sealed = Mock(); sealed.known = 1; seal(sealed); print(sealed.known); show(lambda: sealed.unknown)


async def main():
    waiting = AsyncMock(return_value=3)
    print(await waiting(1), waiting.await_count, waiting.await_args, inspect.iscoroutinefunction(waiting))
    show(waiting.assert_not_awaited); waiting.assert_awaited_once_with(1)
    spec = create_autospec(Service, instance=True); spec.wait.return_value = "waited"; print(await spec.wait(3), type(spec.wait).__name__)
    manager = MagicMock(); manager.__aenter__.return_value = "entered"
    async with manager as value:
        print(value)
    manager.__aiter__.return_value = [1, 2]; print([item async for item in manager])


asyncio.run(main())
