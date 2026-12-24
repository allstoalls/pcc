"""An attribute of an instance hides a method, and an assignment to a class
replaces it, for calls inside the module that defines the class too."""
import replaced_method_provider as provider
from replaced_method_provider import Counter, Quiet, Reader

reader = Reader()
print(reader.read("Ab"))
reader.transform = str
print(reader.read("Ab"), reader.transform("Q"), reader.read_all(["X", 3]))
reader.transform = lambda text: text + "!"
print(reader.read("Ab"), Reader().read("Ab"), "transform" in vars(reader))
del reader.transform
print(reader.read("Ab"))


def shout(target):
    target.transform = str.upper


other = Reader()
shout(other)
print(other.read("Ab"), other.read_all(["a"]))


class Loud(Reader):
    def __init__(self):
        self.reset = self.loud_reset

    def loud_reset(self):
        return "RESET"


print(Loud().again(), Reader().again())
print(provider.level_of(Quiet()), Quiet().end())


def twice(self, by=1):
    self.total += 2 * by
    return self.total


original = Counter.step
print(Counter().run())
Counter.step = twice
print(Counter().run())
setattr(Counter, "step", original)
print(Counter().run())
counter = Counter()
setattr(counter, "step", lambda by=0: ("own", by))
print(counter.run(), Counter().run())
