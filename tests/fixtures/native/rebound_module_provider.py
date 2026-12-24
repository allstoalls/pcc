"""What rebound_modules imports and replaces."""

LEVEL = 3


class Box:
    def __init__(self, number):
        self.number = number

    def twice(self):
        return self.number * 2


def scale(value):
    return value * 2.0
