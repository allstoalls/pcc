"""super() calls with several * and ** operands among explicit ones."""
events = []


def mark(number, value):
    events.append(number)
    return value


class Base:
    def __init__(self, *args, **kwargs):
        self.seen = args, sorted(kwargs.items())

    def take(self, *args, **kwargs):
        return args, sorted(kwargs.items())


class Child(Base):
    def __init__(self):
        super().__init__(mark(1, 0), *mark(2, (1, 2)), mark(3, 3), a=mark(4, 4), **mark(5, {"b": 5}), c=mark(6, 6), **mark(7, {"d": 7}))

    def both(self):
        return super().take(**mark(1, {"a": 1}), **mark(2, {"b": 2}))

    def twice(self):
        return super().take(**mark(1, {"a": 1}), a=mark(2, 2), **mark(3, {"c": 3}))

    def later(self):
        return super().take(*mark(1, [1]), *mark(2, [2]), k=mark(3, 3), **mark(4, {"z": 4}))

    def bad(self):
        return super().take(*mark(1, 5), **mark(2, {"a": 1}))

    def number(self):
        return super().take(**mark(1, {"a": 1}), b=mark(2, 2), **mark(3, 5))


class Items(list):
    def __init__(self, items):
        super().__init__(*mark(1, (items,)), **mark(2, {}), **mark(3, {}))

    def grow(self, *more):
        super().insert(*more, **mark(4, {}))
        return self


class Table(dict):
    def __init__(self, items):
        super().__init__(items, **mark(1, {"a": 1}), b=mark(2, 2), **mark(3, {"c": 3}))

    def again(self):
        super().update(**mark(1, {"d": 1}), b=mark(2, 20), **mark(3, {"e": 3}))
        return self


def tried(call):
    events.clear()
    try:
        print(call(), events)
    except TypeError as error:
        print("TypeError", error, events)


tried(lambda: Child().seen)
child = Child()
for name in ("both", "twice", "later", "bad", "number"):
    tried(getattr(child, name))
tried(lambda: Items([1, 2]))
tried(lambda: Items([1]).grow(0, 7))
tried(lambda: Table({"z": 0}))
tried(lambda: Table([]).again())
