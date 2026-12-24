"""Variables that assigned_variables.py assigns from outside."""


def make():
    return {"a": 1}


class Db:
    name = "db"

    def shown(self):
        return "Db.shown"


db = Db()
other = Db()
table = make()
flag = False
limit = 3
rate: float = 1.5
DEBUG: bool = False
count: int = 0
label = "label"
handler = None
pair = (1, 2)
if limit:
    late = 1


def show():
    return (db.name if db is not None else None, table, flag, limit + 1, rate * 2, DEBUG, count,
            label.upper(), handler is None, pair, late)


def call():
    return handler(3) if handler else "none"


def shown():
    return db.shown(), other.shown()


def bump():
    global count
    count += 1
    return count
