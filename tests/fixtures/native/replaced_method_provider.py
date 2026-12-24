"""Classes whose methods replaced_methods.py replaces on objects and classes."""


class Reader:
    def transform(self, text):
        return text.lower()

    def read(self, text):
        return self.transform(text)

    def read_all(self, texts):
        return [self.transform(text) for text in texts]

    def finish(self):
        return "reader finished"

    def end(self):
        return self.finish()

    def reset(self):
        return "reset"

    def again(self):
        return self.reset()


class Quiet(Reader):
    """Hides its own method and one of its base."""

    def __init__(self):
        self.finish = lambda: "quiet finished"
        self.level = lambda: 1

    def level(self):
        return 2


class Counter:
    total = 0

    def step(self, by=1):
        self.total += by
        return self.total

    def run(self):
        return [self.step(), self.step(by=2), self.step(3)]


def level_of(quiet: Quiet):
    return quiet.level(), quiet.end(), quiet.finish()
