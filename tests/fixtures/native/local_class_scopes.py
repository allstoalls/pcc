"""Two functions with local classes and functions of the same name."""


def first():
    class Thing(Exception):
        tag = "first"

        def __enter__(self):
            return self.tag

        def __exit__(self, *info):
            return False

    def make(x=0):
        return "first", x
    return Thing().tag, make()


def second(value):
    class Thing(Exception):
        tag = "second"

        def __init__(self, *args):
            super().__init__(*args)
            self.seen = value

        def __enter__(self):
            return self.tag, value

        def __exit__(self, *info):
            return False

    def make(x=0):
        return Thing(x, value)
    out = []
    with Thing() as entered:
        out.append(entered)
    with make(3) as entered:
        out.append(entered)
    try:
        raise Thing(1)
    except Thing as error:
        out.append(("caught", error.tag, error.seen))
    try:
        raise make(2)
    except (KeyError, Thing) as error:
        out.append(("caught", error.tag, error.args))
    try:
        raise make(2) from Thing(9)
    except Thing as error:
        out.append((error.args, error.__cause__.args, error.__cause__.tag))
    try:
        raise Thing
    except Thing as error:
        out.append(error.args)
    try:
        assert make().args == (), Thing.tag
    except AssertionError as error:
        out.append(error.args)
    out.append([Thing(i).args for i in range(2)])
    out.append({Thing.tag: make(i).args for i in range(2)})
    out.append(sorted({len(make(1).args), 7}))
    out.append(f"{Thing.tag} {make(5).args!r:>12}")
    out.append(list(Thing(i).tag for i in range(2) if make(i).args))
    holder = {}
    for holder[Thing.tag] in range(2):
        pass
    for holder[len(make(1).args)], other in [(1, 2)]:
        pass
    holder[Thing.tag + "x"], *rest = 1, 2, 3
    out.append(holder)
    out.append(rest)
    out.append(isinstance(make(), Thing))
    out.append((lambda: Thing(4).args)())
    out.append(Thing.tag if make() else None)
    out.append((found := Thing(6)).args)
    out.append(not Thing.tag)
    if Thing.tag == "second" and make().tag != "first":
        out.append("cond")
    count = 0
    while Thing.tag and count < 2:
        count += 1
    out.append(count)
    match make(7):
        case Thing(args=got):
            out.append(got)
    del holder[Thing.tag]
    out.append(holder)

    def inner(kind=Thing):
        return kind.tag, Thing.tag, make(8).args
    out.append(inner())

    class Child(Thing):
        parent = Thing
    out.append((Child(1).tag, Child.parent is Thing, Child(1).seen))

    def generated():
        yield Thing.tag
        yield from make(9).args
        with Thing() as inside:
            yield inside
    out.append(list(generated()))
    return out


print(first())
for line in second([1]):
    print(line)
