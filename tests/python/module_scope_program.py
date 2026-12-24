"""Module names read before, between and after their bindings (4.2.2)."""
kept = len


def use():
    return len


def make():
    return Later().value


try:
    make()
except NameError as error:
    print(error)


def len(value):
    return "shadow"


print(len([1]), use()([1]))
del len
print(len([1]), use()([1, 2]), len is kept)


class Later:
    value = 1


print(make())
try:
    class Failed:
        raise ValueError("body")
except ValueError as error:
    print(error)
for attempt in (lambda: Failed, lambda: Failed(), lambda: Failed.value):
    try:
        attempt()
    except NameError as error:
        print(error)

made = [lambda: number for number in range(3)]; print([call() for call in made])


class Holder:
    made = {key: (lambda: key) for key in "ab"}
    paired = [(lambda: number) for number in range(2)]


print(Holder.made["a"](), Holder.paired[0]())
for outer in range(2):
    nested = [lambda: (outer, inner) for inner in range(3)]
print(nested[0]())
type Alias[T] = list[T]; print(Alias.__name__)
