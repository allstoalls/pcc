# logging.config: dictionaries, files, resolvers, and the errors for wrong ones.
import io, logging, logging.config, logging.handlers, os, sys, tempfile


class Keeper(logging.Handler):
    made = []

    def __init__(self, label="none", **others):
        super().__init__(); self.label = label; self.others = others; self.lines = []; Keeper.made.append(self)

    def emit(self, record):
        self.lines.append(self.format(record))


class Upper(logging.Formatter):
    def format(self, record):
        return super().format(record).upper()


def only_hello(record):
    return "hello" in record.getMessage()


def make_filter(word):
    return lambda record: word not in record.getMessage()


def attempt(config):
    try:
        logging.config.dictConfig(config); print("configured")
    except Exception as error:
        print(type(error).__name__, error, "|", error.__cause__)


stream = io.StringIO()
old = logging.getLogger("old.child")
logging.config.dictConfig({
    "version": 1, "disable_existing_loggers": True,
    "formatters": {"plain": {"format": "%(name)s:%(levelname)s:%(message)s"}, "upper": {"()": Upper, "fmt": "{message}", "style": "{"},
                   "brace": {"format": "{levelname}/{message}/{where}", "style": "{", "defaults": {"where": "here"}}, "named": {"class": "logging.Formatter", "format": "%(message)s!", "validate": True}},
    "filters": {"root_only": {"name": "app"}, "made": {"()": make_filter, "word": "secret"}, "plain": {"()": lambda: only_hello}},
    "handlers": {"stream": {"class": "logging.StreamHandler", "stream": stream, "formatter": "plain", "level": "INFO", "filters": ["root_only"]},
                 "keeper": {"()": Keeper, "label": "cfg://labels.first", "size": 3, "formatter": "upper", "filters": ["made", only_hello], ".": {"extra": "ext://sys.maxsize"}},
                 "memory": {"class": "logging.handlers.MemoryHandler", "capacity": 2, "target": "stream", "flushLevel": "ERROR"}},
    "labels": {"first": "a label"},
    "loggers": {"app": {"level": "DEBUG", "handlers": ["stream", "keeper"], "propagate": False}, "app.memory": {"handlers": ["memory"], "propagate": False, "level": 5}},
    "root": {"level": "WARNING", "handlers": ["keeper"]},
})
app = logging.getLogger("app"); app.info("hello there"); app.debug("hidden hello"); app.warning("hello secret"); logging.getLogger("app.sub").error("child")
logging.getLogger("app.memory").info("kept"); print(repr(stream.getvalue())); logging.getLogger("app.memory").error("now")
print(stream.getvalue()); keeper = Keeper.made[0]; print(keeper.label, keeper.others, keeper.lines, keeper.extra == sys.maxsize, old.disabled, logging.getLogger().level, sorted(logging.getHandlerNames()))
logging.config.dictConfig({"version": 1, "incremental": True, "handlers": {"stream": {"level": "CRITICAL"}}, "loggers": {"app": {"level": "ERROR"}}}); app.error("not written"); print(app.level, logging.getHandlerByName("stream").level)
attempt({}); attempt({"version": 2}); attempt({"version": 1, "handlers": {"h": {"class": "logging.Missing"}}}); attempt({"version": 1, "handlers": {"h": {"class": "logging.StreamHandler", "level": "LOUD"}}})
attempt({"version": 1, "loggers": {"x": {"handlers": ["none"]}}}); attempt({"version": 1, "formatters": {"f": {"format": "%(oops"}}}); attempt({"version": 1, "handlers": {"h": {"class": "logging.StreamHandler", "formatter": "none"}}}); attempt({"version": 1, "disable_existing_loggers": False})
c = logging.config.BaseConfigurator({"a": {"b": [10, {"c": "deep"}]}, "x": "ext://logging.handlers"}); print(c.convert("cfg://a.b[1].c"), c.convert("cfg://a[b][0]"), c.convert("ext://logging.handlers") is logging.handlers, c.config["x"] is logging.handlers, c.convert("plain"), c.resolve("logging.config.dictConfig") is logging.config.dictConfig)
for text in ("cfg://a.z", "cfg://a b", "ext://nowhere.at.all"):
    try:
        c.convert(text)
    except Exception as error:
        print(type(error).__name__, error)
name = os.path.join(tempfile.mkdtemp(), "log.ini")
with open(name, "w") as file:
    file.write("""[loggers]
keys=root,one
[handlers]
keys=out,file
[formatters]
keys=form
[logger_root]
level=NOTSET
handlers=out
[logger_one]
level=INFO
handlers=file
qualname=one.two
propagate=0
[handler_out]
class=StreamHandler
level=ERROR
formatter=form
args=(sys.stdout,)
[handler_file]
class=FileHandler
formatter=form
args=('%(logname)s', 'w')
kwargs={'encoding': 'utf-8'}
[formatter_form]
format=%(levelname)s <%(message)s> %(custom)s
datefmt=%Y
defaults={'custom': 'c'}
""")
logging.config.fileConfig(name, defaults={"logname": name + ".log"}, disable_existing_loggers=False)
logging.getLogger("one.two").info("to the file ü"); logging.getLogger("else").error("to stdout"); logging.getLogger("else").info("no")
print(open(name + ".log", encoding="utf-8").read(), logging.getLogger("one.two").handlers[0].encoding, app.disabled)
for bad in ("absent.ini", os.path.join(os.path.dirname(name), "empty.ini")):
    if bad.endswith("empty.ini"):
        open(bad, "w").close()
    try:
        logging.config.fileConfig(bad)
    except Exception as error:
        print(type(error).__name__, str(error).replace(os.path.dirname(name), "ROOT"))
print(logging.config.valid_ident("a_b"), logging.config.IDENTIFIER.pattern, logging.config.DEFAULT_LOGGING_CONFIG_PORT)
