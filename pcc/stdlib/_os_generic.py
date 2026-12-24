"""``os.GenericAlias``, which needs the ``types`` module, for the programs that
subscript ``os.PathLike`` or name it."""

GenericAlias = type(list[int])
