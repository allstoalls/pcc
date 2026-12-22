"""The result of a function stored in an instance attribute is released."""


class Later:
    def __await__(self):
        yield 1


async def body(name):
    try:
        await Later()
    finally:
        print(name, "finally")


def gen(name):
    try:
        yield 1
    finally:
        print(name, "gen finally")


class Holder:
    def __init__(self, function, arguments):
        self.function = function
        self.arguments = arguments
        self.body = None

    def start(self):
        self.body = self.function(*self.arguments)
        return self.body.send(None)

    def start_try(self):
        self.body = self.function(*self.arguments)
        try:
            return self.body.send(None)
        except StopIteration:
            self.body = None
        except BaseException:
            raise


def plain(function):
    h = Holder(function, ("plain",))
    h.body = function("plain")
    h.body.send(None)
    h = None
    print("- plain")


def started(function):
    h = Holder(function, ("started",))
    h.start()
    h = None
    print("- started")


def tried(function):
    h = Holder(function, ("tried",))
    h.start_try()
    h = None
    print("- tried")


def local(function):
    b = function("local")
    b.send(None)
    b = None
    print("- local")


def in_list(function):
    b = [function("list")]
    b[0].send(None)
    b = None
    print("- list")


for function in (body, gen):
    local(function)
    in_list(function)
    plain(function)
    started(function)
    tried(function)


class Value:
    name = "unnamed"

    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("del", self.name)


class Callbacks:
    def __init__(self, function):
        self.function = function

    def ignored(self):
        self.function("ignored")

    def keyword(self):
        self.function(name="keyword")

    def unpacked(self):
        self.function(**{"name": "unpacked"})

    def returned(self):
        return self.function("returned")

    def nested(self):
        print(self.function("nested").name)

    def assigned(self):
        value = self.function("assigned")
        value = None
        print("after assigned")

    def raised(self):
        try:
            self.function("raised", 1)
        except TypeError:
            print("raised")


callbacks = Callbacks(Value)
for action in (callbacks.ignored, callbacks.keyword, callbacks.unpacked, callbacks.returned,
               callbacks.nested, callbacks.assigned, callbacks.raised):
    action()
    print("-", action.__name__)
