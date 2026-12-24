# logging.config.listen, and a queue handler with its listener.
import json
import logging
import logging.config
import logging.handlers
import socket
import struct
import time


class Lines(logging.Handler):
    def __init__(self, target, level=0):
        super().__init__(level)
        self.target = target

    def emit(self, record):
        self.target.append(self.format(record))


logging.config.dictConfig({
    "version": 1,
    "handlers": {"lines": {"()": Lines, "target": []},
                 "queue": {"class": "logging.handlers.QueueHandler", "handlers": ["lines"], "respect_handler_level": True}},
    "root": {"level": "INFO", "handlers": ["queue"]},
})
listener = logging.getHandlerByName("queue").listener
listener.start()
logging.getLogger().info("through the queue")
logging.getLogger().debug("not shown")
listener.stop()
print(logging.getHandlerByName("lines").target, type(listener).__name__)

server = logging.config.listen(0, verify=lambda data: data if b"refuse" not in data else None)
server.start()
server.ready.wait()
for config in ({"version": 1, "disable_existing_loggers": False, "loggers": {"net": {"level": 7}, "refuse": {"level": 5}}},
               {"version": 1, "disable_existing_loggers": False, "loggers": {"net": {"level": "CRITICAL"}}}):
    data = json.dumps(config).encode()
    with socket.create_connection(("localhost", server.port)) as connection:
        connection.sendall(struct.pack(">L", len(data)) + data)
        connection.shutdown(socket.SHUT_WR)
        connection.recv(1)
for _ in range(200):
    if logging.getLogger("net").level == 50:
        break
    time.sleep(0.02)
print(logging.getLogger("net").level, logging.getLogger("refuse").level)
logging.config.stopListening()
server.join(10)
print(server.is_alive())
