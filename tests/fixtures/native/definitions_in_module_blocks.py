"""Functions and classes defined in the blocks of a module, and definitions
that share a name."""
import sys

BIG = len(sys.argv) > 100

if not BIG:
    def adder(a):
        def add(b):
            return a + b
        return add

    class Holder:
        class Inner:
            tag = "inner"

            def tags(self):
                return [name for name in (self.tag, type(self).__qualname__)]

        def bind(self, n):
            def add(k):
                return self, n + k
            return add

        def pair(self, n):
            return lambda k: (n, k, type(self).__name__)

        def each(self):
            def numbers():
                yield 1
                yield 2
            return list(numbers())

        def local_class(self):
            class Local:
                def owner(this):
                    return self

                def name(this):
                    return super().__repr__()[:0] + type(this).__qualname__
            return Local()
else:
    def adder(a):
        return None

print(adder(1)(2), Holder().bind(3)(4)[1], Holder().pair(1)(2), Holder().each())
holder = Holder()
print(holder.local_class().owner() is holder, holder.local_class().name())
print(Holder.Inner().tags())

try:
    raise KeyError("missing")
except KeyError as error:
    def report(prefix):
        def text(value):
            return prefix + ":" + value
        return text
    print(report("key")(error.args[0]))
else:
    def report(prefix):
        return None
finally:
    def last(values):
        return sorted(values, key=lambda value: -value)
print(last([1, 3, 2]))

counters = []
for start in (10, 20):
    def counter(count=start):
        def step():
            nonlocal count
            count += 1
            return count
        return step
    counters.append(counter())
print([step() for step in counters], [step() for step in counters])

while True:
    class Loop:
        def run(self):
            def inside():
                return self
            return inside() is self
    break
print(Loop().run())


# Two definitions of one name: only the first keeps its parameter in a cell.
def redefined(a):
    def step():
        nonlocal a
        a = a + 1
        return a
    return step()


class Same:
    def redefined(self, a):
        return a

    @property
    def value(self):
        def read():
            nonlocal self
            self = (self,)
            return len(self)
        return read()

    @value.setter
    def value(self, new):
        self.kept = new


kept = redefined


def redefined(a):
    return a


same = Same()
same.value = 7
print(kept(1), redefined(1), same.redefined(5), same.kept, same.value)
