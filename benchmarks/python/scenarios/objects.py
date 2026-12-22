"""Unannotated classes: allocation, attributes, method calls and cycles.

Each round builds a doubly linked list, walks it and drops it, so reference
counting and the cycle collector both have work to do.
"""


class Node:
    def __init__(self, value, previous):
        self.value = value
        self.previous = previous
        self.next = None

    def scaled(self, factor):
        return self.value * factor


def build(size):
    first = last = Node(0, None)
    for value in range(1, size):
        node = Node(value, last)
        last.next = node
        last = node
    return first


def walk(node):
    total = 0
    while node is not None:
        total += node.scaled(3)
        node = node.next
    return total


def main():
    total = 0
    for _ in range(100):
        total += walk(build(50_000))
    print(total)


if __name__ == "__main__":
    main()
