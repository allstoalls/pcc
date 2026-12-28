"""A compiled sibling for the class feature cases."""


class Origin:
    def __init__(self, value, *, step=0):
        self.value = value + step

    def read(self):
        return self.value


# The consumer must resolve the attribute from the module at execution time.
exports = {"Published": Origin}
for name in exports:
    globals()[name] = exports[name]
