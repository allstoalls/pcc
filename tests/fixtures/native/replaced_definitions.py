"""Functions, classes and imports of a module that another module replaces."""
import replaced_provider as provider
from replaced_provider import call, hook as before


def mine():
    return 2


class Other(provider.Box):
    size = 7


class Clock:
    def monotonic(self):
        return "tick"


def main():
    print(provider.call(), provider.held(), before(), provider.kept())
    provider.hook = mine
    print(provider.call(), provider.held(), provider.hook is mine, provider.Runner().run(), before(), call())
    from replaced_provider import hook as after
    print(after())
    provider.hook = provider.__hook__
    print(provider.call(), provider.held(), after(), provider.hook.__name__, provider.hook.__qualname__)
    print(provider.make().area(), isinstance(provider.make(), provider.Box))
    provider.Box = Other
    print(provider.make().area(), provider.Box is Other, type(provider.make()).__name__)
    provider.time = Clock()
    print(provider.now())
    setattr(provider, "hook", lambda: 5)
    print(provider.call(), before())


main()
