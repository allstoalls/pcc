"""Import a submodule but look up the result on its private package head."""


class Reader:
    def repeat(self, count: int) -> int:
        result = 0
        for _ in range(count):
            import __private_support.leaf
            result += __private_support.leaf.value
        return result


def private_dotted(count: int) -> int:
    return Reader().repeat(count)


CASES = {"python.imports.private-dotted": (private_dotted, 448)}
