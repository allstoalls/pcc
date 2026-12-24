"""The module that rebound_star_imports imports from."""


def conventions():
    return {"point": "."}


def compare(left, right):
    return (left > right) - (left < right)


class Record:
    def kind(self):
        return "imported"


LIMIT = 127
