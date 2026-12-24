"""Another module assigns names that a module has from a star import."""
import replaced_star_provider as provider
import replaced_star_source as source


class Other:
    name = "other"


print(provider.use(), provider.is_reader(Other()))
provider.Reader = Other
print(provider.use(), provider.is_reader(Other()), provider.Reader, source.Reader)
setattr(provider, "label", lambda: "new")
provider.LIMIT = 4
print(provider.use(), source.label(), source.LIMIT)
provider.Reader = source.Reader
provider.label = source.label
print(provider.use(), provider.is_reader(source.Reader()), provider.label.__name__)
