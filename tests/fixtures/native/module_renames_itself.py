# A definition has the __name__ of its module as __module__, also a new one.
def before():
    pass


class Before:
    pass


__name__ = "other.name"


def after():
    pass


class After:
    def method(self):
        pass


class Meta(type):
    pass


class Made(metaclass=Meta):
    pass


print(before.__module__, Before.__module__, after.__module__, After.__module__, After.method.__module__, Made.__module__)
print(Before, After, Made, (lambda: 0).__module__, __name__)
