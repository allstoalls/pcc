"""isinstance against every builtin class, by name, in a tuple and as a value."""


class Descriptors:
    @property
    def size(self):
        return 3

    @staticmethod
    def helper():
        pass

    @classmethod
    def make(cls):
        pass


class Child(Descriptors):
    def parent(self):
        return super()


members = Descriptors.__dict__
SUBJECTS = [
    ("property", members["size"]), ("staticmethod", members["helper"]), ("classmethod", members["make"]),
    ("property()", property()), ("super", Child().parent()),
    ("object", object()), ("type", type), ("class", Descriptors), ("instance", Descriptors()),
    ("memoryview", memoryview(b"ab")), ("range", range(3)), ("slice", slice(1)), ("zip", zip()),
    ("map", map(str, ())), ("filter", filter(None, ())), ("enumerate", enumerate(())), ("reversed", reversed([])),
    ("reversed tuple", reversed((1, 2))), ("int", 7), ("bool", True), ("str", "s"), ("none", None), ("list", [1]), ("len", len),
]


def by_name(o):
    return [
        isinstance(o, property), isinstance(o, staticmethod), isinstance(o, classmethod), isinstance(o, super),
        isinstance(o, object), isinstance(o, type), isinstance(o, memoryview), isinstance(o, range),
        isinstance(o, slice), isinstance(o, zip), isinstance(o, map), isinstance(o, filter),
        isinstance(o, enumerate), isinstance(o, reversed),
    ]


def in_tuple(o):
    return [
        isinstance(o, (property, float)), isinstance(o, (float, staticmethod)), isinstance(o, (classmethod, float)),
        isinstance(o, (float, super)), isinstance(o, (object, float)), isinstance(o, (float, type)),
        isinstance(o, (memoryview, float)), isinstance(o, (float, range)), isinstance(o, (slice, float)),
        isinstance(o, (float, zip)), isinstance(o, (map, float)), isinstance(o, (float, filter)),
        isinstance(o, (enumerate, float)), isinstance(o, (float, reversed)),
    ]


CLASSES = [
    property, staticmethod, classmethod, super, object, type, memoryview, range, slice, zip, map, filter, enumerate,
    reversed,
]


def as_value(o):
    return [isinstance(o, cls) for cls in CLASSES]


for name, subject in SUBJECTS:
    answers = by_name(subject)
    print(name, "".join("x" if answer else "." for answer in answers),
          answers == in_tuple(subject), answers == as_value(subject), type(subject).__name__)

# The names can be used directly, without a parameter in between.
print(isinstance(members["size"], property), isinstance(members["helper"], staticmethod),
      isinstance(members["make"], classmethod), isinstance(Child().parent(), super), isinstance(3, property))


def shadowed(o):
    property = int
    return isinstance(o, property), isinstance(o, (property, str))


print(shadowed(3), shadowed(members["size"]))


def unknown(o):
    return isinstance(o, Unknown)


try:
    unknown(3)
except NameError as error:
    print(error)
