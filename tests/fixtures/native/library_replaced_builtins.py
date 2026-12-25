import builtins, gettext
from unittest import mock

gettext.install("pcc")
print(_("text"))


class Reader:
    limit = len("four")

    def read(self, name, *, mode="r"):
        with open(name, mode) as file:
            return [line.strip() for line in file]


def ask(prompt):
    answer = input(prompt)
    return f"{len(answer)}:{answer!r:>{len(answer) + 6}}"


def shadow(open):
    return open("shadowed")


def nested():
    def inner():
        return [open(name) for name in "ab"], (lambda: open("c"))()
    return inner()


def own():
    print = "local"
    return print


with mock.patch("builtins.open", mock.mock_open(read_data="a\nb\n")) as fake:
    print(Reader().read("x"))
print(fake.call_args)
with mock.patch("builtins.input", return_value="typed"), mock.patch.object(builtins, "len", side_effect=[3, 9]):
    print(ask("?"))
print(len("abc"), shadow(str.upper), own())
with mock.patch("builtins.open", side_effect=OSError("closed")):
    try:
        nested()
    except OSError as error:
        print("refused", error)
setattr(builtins, "trace", lambda *args: ("traced",) + args)
print(trace(1, 2))
vars(builtins)["answer"] = 42
print(answer, "answer" in dir(builtins))
del builtins.answer
try:
    answer
except NameError as error:
    print(error, error.name)
with mock.patch("builtins.print") as fake:
    print("hidden", end="")
print(fake.mock_calls)
print(Reader.limit, sorted([3, 1]), max(2, 5))
