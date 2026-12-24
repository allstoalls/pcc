"""Enum._convert_ gives new values to names that a module has from a star import."""
import converted_star_provider
from converted_star_provider import BRANCH, TAIL as tail

print(repr(converted_star_provider.PLAIN), repr(converted_star_provider.BRANCH), repr(converted_star_provider.TAIL))
names = converted_star_provider.__dict__
print(repr(names["PLAIN"]), repr(names["BRANCH"]), repr(getattr(converted_star_provider, "TAIL")))
print(repr(BRANCH), repr(tail), converted_star_provider.own_view(), converted_star_provider.Kinds(7) is BRANCH)
print(sorted(name for name in names if name.isupper()), hasattr(converted_star_provider, "ONLY_THERE"))
