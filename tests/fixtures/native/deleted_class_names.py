"""``del`` of a class: the name is unbound, the class lives on."""
import deleted_class_provider as provider

print([n for n in dir(provider) if n[:1] != "_"], hasattr(provider, "Gone"), "Gone" in vars(provider))
for n in ("Gone", "helper", "number", "Base"):
    try: print(getattr(provider, n))
    except AttributeError as e: print(e)
try: provider.Gone
except AttributeError as e: print(e)
from deleted_class_provider import *
try: Gone
except NameError as e: print(e)
try: from deleted_class_provider import Gone
except ImportError as e: print(type(e).__name__)
print(Kept, Kept.__name__, Kept(3).copy().n, Kept.limit, Kept.__doc__, Child().hello(), Child.__mro__, type(provider.early), make())


class Local: x = 1


kept = Local(); del Local
print(type(kept), kept.x)
try: Local()
except NameError as e: print(e)


class Local: x = 2


print(Local().x, type(kept) is Local)


# A class's own __call__ belongs to its instances, including when a later
# statement deletes or reuses the class name (Python data model 3.3.6).
class Factory:
    def __call__(self, value):
        return value


first = Factory()
Alias = Factory
Left = Right = Factory
second = Factory()
del Factory
print(first(11), second(13), first is second, type(first) is Alias)
print(Alias()(17), Left()(19), Right()(23), Left is Right)
try:
    Factory()
except NameError:
    print("deleted")


class Modifier:
    def __call__(self, value):
        return value + 1


Modifier = Modifier()
print(Modifier(27))
