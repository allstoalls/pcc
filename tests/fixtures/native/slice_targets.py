# A slice or item of a value whose type is not that of its first value, and of values without items.
class Digits:
    def __init__(self, many):
        self.digits = ()
        self.text = ""
        self.count = 0
        if many:
            self.digits = list(range(6))
            self.digits[:2] = ["a", "b", "c"]
            self.text = list("words")
            self.text[1:3] = "XY"
            self.count = [1, 2, 3]
            self.count[1:] = (7,)


def attempt(label, function):
    try:
        print(label, function())
    except Exception as error:
        print(label, type(error).__name__, error)


one = Digits(True)
print(one.digits, one.text, one.count, one.digits[1:3], one.count[:1], one.text[-2:])
del one.digits[:2]
del one.count[0]
del one.text[0:2]
print(one.digits, one.count, one.text)
two = Digits(False)
number, real, words, pair, flag = 5, 2.5, "words", (1, 2, 3), True


def store_pair():
    pair[0:1] = (4,)


def store_words():
    words[0:1] = "x"


def store_number():
    number[0:1] = "x"


def store_field():
    two.digits[:1] = [1]


def delete_pair():
    del pair[0:1]


def delete_words():
    del words[0]


def delete_number():
    del number[0]


def delete_real():
    del real[1:2]


def store_dict():
    table = {}
    table[1:2] = "slice key"
    print(table, table[1:2])
    del table[1:2]
    return table


def store_range():
    span = range(5)
    span[0:1] = [1]


def bytes_items():
    data = bytearray(b"abcdef")
    data[1:3] = b"XYZ"
    del data[0]
    del data[-2:]
    return data


for name, function in list(globals().items()):
    if name.startswith(("store_", "delete_", "bytes_")):
        attempt(name, function)
attempt("number", lambda: number[0:1])
attempt("real", lambda: real[1:])
attempt("flag", lambda: flag[:2])
attempt("dict", lambda: {}[1:2])
group, nothing = {1}, None
attempt("set", lambda: group[0:1])
attempt("range", lambda: range(9)[2:5])
attempt("none", lambda: nothing[0:1])
