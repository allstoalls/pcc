"""super() stops at a builtin type before a class that follows it in the MRO."""
class Log:
    def __init__(self, *args, **kwargs):
        print("Log", args, kwargs)

    def append(self, item):
        print("Log.append", item)

    def get(self, key):
        return "Log.get"

    def add(self, item):
        print("Log.add", item)

    def upper(self):
        return "Log.upper"

    def count(self, item):
        return "Log.count"

    def with_traceback(self, tb):
        return "Log.with_traceback"

    def only(self):
        return "Log.only"


class Items(list):
    def __init__(self, items):
        super().__init__(items)

    def append(self, item):
        super().append(item)


class Table(dict):
    def __init__(self, items):
        super().__init__(items)

    def get(self, key):
        return super().get(key)


class Names(set):
    def __init__(self, items):
        super().__init__(items)

    def add(self, item):
        super().add(item)


class Text(str):
    def upper(self):
        return super().upper()


class Pair(tuple):
    def count(self, item):
        return super().count(item)


class Problem(Exception):
    def __init__(self, *args):
        super().__init__(*args)

    def with_traceback(self, tb):
        return super().with_traceback(tb)


class Lookup(KeyError):
    def __init__(self, *args):
        super().__init__(*args)


class ItemsLog(Items, Log):
    def only(self):
        return super().only()


class TableLog(Table, Log):
    def only(self):
        return super().only()


class NamesLog(Names, Log):
    def only(self):
        return super().only()


class TextLog(Text, Log):
    def __init__(self, text):
        pass

    def only(self):
        return super().only()


class PairLog(Pair, Log):
    def __init__(self, items):
        pass


class ProblemLog(Problem, Log):
    def only(self):
        return super().only()


class LookupLog(Lookup, Log):
    pass


for _ in range(2):
    items = ItemsLog([1])
    items.append(2)
    table = TableLog({"a": 1})
    names = NamesLog([1])
    names.add(1)
    problem = ProblemLog("p", 1)
    print(items, table, table.get("a"), names, problem.args, LookupLog("k").args)
    print(TextLog("ab").upper(), PairLog((1, 1)).count(1), problem.with_traceback(None) is problem)
    print(items.only(), table.only(), names.only(), TextLog("ab").only(), problem.only())
    print([cls.__name__ for cls in ItemsLog.__mro__], [cls.__name__ for cls in ProblemLog.__mro__])


class Mixed(Log, dict):
    def __init__(self, items):
        super().__init__(items)
        super(Log, self).__init__(items)


class Late(dict, Log):
    def __init__(self, items, **more):
        super().__init__(items, **more)
        super(dict, self).__init__(items, **more)


print(Mixed({"a": 1}), Late({"a": 1}, b=2))
