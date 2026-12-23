"""isinstance() and issubclass() through a metaclass's own methods."""
class Meta(type):
    def __instancecheck__(cls, value):
        print("instancecheck", cls.__name__)
        return cls.__subclasscheck__(type(value))

    def __subclasscheck__(cls, other):
        print("subclasscheck", cls.__name__, other.__name__)
        return other in cls.known


class Base(metaclass=Meta):
    known = [list]

    def hello(self):
        return "hello"


class Child(Base):
    known = [int]

    def __len__(self):
        return 3


def check(value, cls):
    return isinstance(value, cls)


item = Child()
print(isinstance([], Base), isinstance(1, Base), issubclass(list, Base))
print(check(item, Child), check(item, Base), check([], Base), check(1, (str, Base, Child)))
print(item.hello(), len(item), type(item).__name__, type(Child).__name__)
try:
    issubclass(list, 3)
except TypeError as error:
    print(error)
