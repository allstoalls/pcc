"""Loggers, their levels and what they write to standard error."""
import logging
import sys

sys.stderr = sys.stdout
log = logging.getLogger("one.two")
parent = logging.getLogger("one")
print(log is logging.getLogger("one.two"), log.parent is parent, parent.parent is logging.getLogger(), log.name, log)
print(log.getEffectiveLevel(), log.isEnabledFor(logging.INFO), logging.getLevelName(20), logging.getLevelName("ERROR"))
log.info("not written")
log.warning("plain %s %r", "text", "quoted")
log.error("%(a)d and %(b)s", {"a": 1, "b": 2})
log.critical("100%")
try:
    int("x")
except ValueError as error:
    log.exception("failed with %d", 3)
    log.error("again", exc_info=error)
logging.getLogger("one").setLevel(logging.ERROR)
log.warning("below the parent's level")
log.setLevel("DEBUG")
print(log.getEffectiveLevel(), logging.getLogger("one").getEffectiveLevel(), log.getChild("three").name)
logging.disable(logging.ERROR)
log.error("disabled")
log.critical("still written")
logging.disable(logging.NOTSET)
for level in ("LOUD", 1.5):
    try:
        log.setLevel(level)
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)
logging.basicConfig(level=logging.INFO, format="%(levelname)s|%(name)s|%(message)s")
logging.basicConfig(level=logging.DEBUG)
logging.info("root %s", "message")
logging.debug("not written")
log.debug("child %d", 5)
logging.basicConfig(force=True)
logging.warning("default format")
