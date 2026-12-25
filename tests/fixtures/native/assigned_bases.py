"""``__bases__`` of another module's classes, assigned through the module, an
imported name, ``setattr`` and ``type.__setattr__``."""
import assigned_bases_provider as provider
from assigned_bases_provider import Base, Other, Secure, Service, Untouched, is_base, serve, serve_base


class Local(Secure):
    def handle(self):
        return "local " + super().handle()


class Trace:
    def __init__(self, name):
        self.lines = [name]
        super().__init__(name)

    def handle(self):
        self.lines.append("trace")
        return "trace " + super().handle()


def show(title, *values):
    print(title, *values, sep=" | ")


services = [Service("a"), Secure("b"), Local("c")]


def all_of_them(title):
    for service in services:
        show(title, serve(service), serve_base(service), is_base(service))
    show(title, [[k.__name__ for k in type(service).__mro__] for service in services])


all_of_them("before")
for service in services:
    # Fields that only instances made after the assignment would have.
    service.log = []
provider.Service.__bases__ = (Other,)
all_of_them("module")
fresh = Local("d")
show("fresh", serve(fresh), sorted(vars(fresh)), fresh.log)
setattr(Service, "__bases__", (Base,))
all_of_them("setattr")
type.__setattr__(Service, "__bases__", (Trace, Other))
fresh = Local("e")
show("trace", serve(fresh), fresh.lines, sorted(vars(fresh)))
try:
    serve(services[0])
except AttributeError as error:
    show("trace", error)
Service.__bases__ += (Base,)
show("added", Service.__bases__, serve(Secure("f")))
show("untouched", Untouched("g").run(), Untouched.__mro__)
try:
    Base.__bases__ = (Secure,)
except TypeError as error:
    show("cycle", error)
Untouched.__bases__ = Service.__bases__
show("shared", Untouched("h").run())
