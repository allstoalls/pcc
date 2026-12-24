import _collections_abc as c, collections.abc
for name in ("GenericAlias EllipsisType FunctionType bytes_iterator bytearray_iterator dict_keyiterator dict_valueiterator dict_itemiterator list_iterator list_reverseiterator range_iterator longrange_iterator set_iterator str_iterator tuple_iterator zip_iterator dict_keys dict_values dict_items mappingproxy framelocalsproxy generator coroutine async_generator").split():
    print(name, getattr(c, name))
print(c.dict_keys is type({}.keys()), c.generator is type((n for n in ())), c.__name__, sorted(c.__all__) == sorted(collections.abc.__all__), c.Sequence is collections.abc.Sequence)
try: c.nothing
except AttributeError as error: print(error)
from _collections_abc import dict_items; print(isinstance({}.items(), dict_items), issubclass(dict_items, c.ItemsView))
