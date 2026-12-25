"""Classes that assigned_bases.py gives other bases from outside."""


class Base:
    kind = "base"

    def __init__(self, name):
        self.name = name
        self.count = 0

    def handle(self):
        self.count += 1
        return f"base {self.name} {self.count}"

    def run(self):
        return [self.handle(), self.kind]


class Other:
    kind = "other"

    def __init__(self, name):
        self.count = 10
        self.log = []
        self.name = name

    def handle(self):
        self.count += 1
        self.log.append(self.count)
        return f"other {self.name} {self.log}"

    def run(self):
        return (self.handle(), self.kind)


class Service(Base):
    def __init__(self, name):
        super().__init__(name)
        self.port = 80

    def handle(self):
        return "service " + super().handle() + f" at {self.port}"


class Secure(Service):
    kind = "secure"

    def handle(self):
        return "secure " + Service.handle(self)


class Untouched(Base):
    def handle(self):
        return "untouched " + super().handle()


def serve(service: Service):
    return service.run()


def serve_base(service: Base) -> str:
    return service.handle()


def is_base(value):
    return isinstance(value, Base), isinstance(value, Other), isinstance(value, Service)
