"""Load the frozen proxy service for its thirty minutes and report the metrics that the catalogue asks for.

    python -m scripts.qualification.cpython_replacement.service_longrun --report R.json -- SERVICE...

SERVICE is a command that starts pproxy, compiled or under CPython; the
listener options are appended. Clients send HTTP and SOCKS5 requests with
bodies in both directions, half-closed uploads and aborted connections, and
compare every byte that comes back. The configuration reloads every minute
while the clients wait. Duration, warmup, sample interval and limits are those
of the workload in the catalogue unless an option says otherwise, and the
report says when one did.

A program that nobody changed does not tell its collector's pauses. A pause
that begins while a client waits for the service is part of that request's
latency, and the clients leave no moment without one, so the longest latency
bounds every pause. ``gc_pause_p95_seconds`` in the report is that bound.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import random
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time

from .workloads import load_workload_catalog

WORKLOAD = "cpy-l1-pproxy-service-1-9-5"
SCHEMA = "pcc.cpython-replacement.service-longrun.v1"
CLIENTS = 8
SIZES = (0, 100, 3000, 70000, 400000)
UPLOADS = (0, 0, 250, 45000)
KINDS = {"http": 10, "socks": 10, "abort": 1}
RELOAD_SECONDS = 60


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def read_until_close(sock):
    chunks = []
    while chunk := sock.recv(65536):
        chunks.append(chunk)
    return b"".join(chunks)


def body_of(size, seed):
    return random.Random(seed).randbytes(size)


class Origin:
    """Answers ``POST /SIZE/SEED`` with the request's body and SIZE bytes more."""

    def __init__(self):
        self.socket = socket.create_server(("127.0.0.1", 0), backlog=256)
        self.port = self.socket.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.socket.accept()
            except OSError:
                return
            threading.Thread(target=self.reply, args=(conn,), daemon=True).start()

    def reply(self, conn):
        with conn:
            conn.settimeout(30)
            try:
                data = b""
                while b"\r\n\r\n" not in data:
                    if not (chunk := conn.recv(65536)):
                        return
                    data += chunk
                head, _, body = data.partition(b"\r\n\r\n")
                length = int(head.lower().split(b"content-length: ")[1].split(b"\r\n")[0])
                while len(body) < length:
                    if not (chunk := conn.recv(65536)):
                        return
                    body += chunk
                size, seed = head.split(b" ")[1].rsplit(b"/", 2)[-2:]
                answer = body + body_of(int(size), int(seed))
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(answer) + answer)
            except OSError:  # an aborted request
                pass


class Load:
    """The clients, what they measured and every answer that was wrong."""

    def __init__(self, proxy, origin):
        self.proxy, self.origin = proxy, origin
        self.samples, self.errors = [], []
        self.aborted = self.bytes = self.busy = 0
        self.stop, self.open = threading.Event(), threading.Event()
        self.lock = threading.Lock()
        self.idle = threading.Condition(self.lock)
        self.open.set()

    def request(self, rng, kind):
        size, seed = rng.choice(SIZES), rng.randrange(1 << 30)
        # pproxy looks for a request line in every block of an HTTP upload.
        upload = body_of(rng.choice(UPLOADS), rng.random()).hex().encode()
        target = f"/{size}/{seed}"
        with socket.create_connection(("127.0.0.1", self.proxy), timeout=30) as sock:
            if kind == "socks":
                self.greet(sock)
            else:
                target = f"http://127.0.0.1:{self.origin}{target}"
            sock.sendall(
                f"POST {target} HTTP/1.1\r\nHost: 127.0.0.1:{self.origin}\r\n"
                f"Content-Length: {len(upload)}\r\nConnection: close\r\n\r\n".encode()
            )
            if kind == "abort":
                sock.sendall(upload[:len(upload) // 2])
                return None
            sock.sendall(upload)
            if kind == "socks":
                sock.shutdown(socket.SHUT_WR)  # only the answer's direction stays open
            answer = read_until_close(sock)
        head, _, body = answer.partition(b"\r\n\r\n")
        if not head.startswith(b"HTTP/1.1 200"):
            raise ValueError(f"the answer begins with {head[:200]!r}")
        if body != upload + body_of(size, seed):
            raise ValueError(f"another body: {len(body)} of {len(upload) + size} bytes")
        return len(upload) + len(body)

    def greet(self, sock):
        sock.sendall(b"\x05\x01\x00")
        if (reply := sock.recv(2)) != b"\x05\x00":
            raise ValueError(f"SOCKS greeting {reply!r}")
        sock.sendall(b"\x05\x01\x00\x01\x7f\x00\x00\x01" + self.origin.to_bytes(2, "big"))
        reply = b""
        while len(reply) < 10:
            if not (chunk := sock.recv(10 - len(reply))):
                break
            reply += chunk
        if len(reply) < 10 or reply[:2] != b"\x05\x00":
            raise ValueError(f"SOCKS answer {reply!r}")

    def client(self, number):
        rng = random.Random(number)
        while not self.stop.is_set():
            self.open.wait()
            kind = rng.choices(list(KINDS), list(KINDS.values()))[0]
            with self.lock:
                self.busy += 1
            start = time.monotonic()
            try:
                count = self.request(rng, kind)
                with self.lock:
                    if count is None:
                        self.aborted += 1
                    else:
                        self.samples.append((start, time.monotonic() - start))
                        self.bytes += count
            except Exception as error:
                with self.lock:
                    self.errors.append({"at": start, "kind": kind, "error": f"{type(error).__name__}: {error}"[:400]})
                time.sleep(0.1)
            finally:
                with self.lock:
                    self.busy -= 1
                    self.idle.notify_all()

    def pause(self):
        self.open.clear()
        with self.lock:
            self.idle.wait_for(lambda: self.busy == 0, timeout=60)


class Service:
    def __init__(self, command, log):
        self.proxy, self.control = free_port(), free_port()
        self.options = [
            "-l", f"http+socks5://127.0.0.1:{self.proxy}", "-l", f"httpadmin://127.0.0.1:{self.control}", "-r", "direct://",
        ]
        self.process = subprocess.Popen([*command, *self.options], stdout=log, stderr=log, start_new_session=True)

    def running(self):
        return self.process.poll() is None

    def listens(self, port, timeout):
        limit = time.monotonic() + timeout
        while time.monotonic() < limit:
            if not self.running():
                raise SystemExit(f"the service ended with {self.process.returncode}")
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                return
            except OSError:
                time.sleep(0.05)
        raise SystemExit(f"the service does not listen after {timeout} s")

    def admin(self, method, path, body=b""):
        with socket.create_connection(("127.0.0.1", self.control), timeout=30) as sock:
            sock.sendall(
                f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body
            )
            return json.loads(read_until_close(sock).partition(b"\r\n\r\n")[2])

    def reload(self):
        self.admin("GET", "/status")
        self.admin("POST", "/configs", " ".join(self.options).encode())
        time.sleep(0.5)
        self.listens(self.proxy, 30)

    def resources(self):
        root = Path("/proc") / str(self.process.pid)
        fields = dict(line.split(":", 1) for line in (root / "status").read_text().splitlines())
        ticks = (root / "stat").read_text().rpartition(")")[2].split()
        return {
            "rss_bytes": int(fields["VmRSS"].split()[0]) * 1024, "rss_peak_bytes": int(fields["VmHWM"].split()[0]) * 1024,
            "threads": int(fields["Threads"]), "files": len(list((root / "fd").iterdir())),
            "cpu_seconds": (int(ticks[11]) + int(ticks[12])) / os.sysconf("SC_CLK_TCK"),
        }

    def end(self):
        self.process.send_signal(signal.SIGINT)
        return self.process.wait(30)

    def kill(self):
        if self.running():
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait()


def theil_sen(points):
    """The median slope over all pairs of points."""
    slopes = [(y2 - y1) / (x2 - x1) for i, (x1, y1) in enumerate(points) for x2, y2 in points[i + 1:]]
    return statistics.median(slopes) if slopes else 0.0


def quantile(ordered, part):
    return ordered[min(len(ordered) - 1, int(len(ordered) * part))] if ordered else None


def drive(service, load, seconds, interval):
    """Keep the clients busy and take the service's resources at each interval."""
    begin = time.monotonic()
    clients = [threading.Thread(target=load.client, args=(number,), daemon=True) for number in range(CLIENTS)]
    for client in clients:
        client.start()
    samples, reloads = [], 0
    while (at := time.monotonic() - begin) < seconds and service.running():
        samples.append({"at": round(at, 3), "requests": len(load.samples), **service.resources()})
        if at >= RELOAD_SECONDS * (reloads + 1):
            load.pause()
            service.reload()
            load.open.set()
            reloads += 1
        time.sleep(interval)
    load.stop.set()
    load.open.set()
    for client in clients:
        client.join()
    return begin, samples, reloads


def verdict(metrics, limits, alive, status):
    """The limits of the catalogue that the run did not keep."""
    growth = metrics["rss_growth_bytes_per_hour"] / metrics["rss_peak_bytes"]
    kept = {
        "max_error_count": metrics["error_count"] <= limits["max_error_count"],
        "max_rss_growth_fraction_of_peak_per_hour": growth <= limits["max_rss_growth_fraction_of_peak_per_hour"],
        "max_gc_pause_p95_seconds": metrics["gc_pause_p95_seconds"] is not None
        and metrics["gc_pause_p95_seconds"] <= limits["max_gc_pause_p95_seconds"],
        "service-stayed-up": alive, "clean-shutdown": status == 0,
    }
    return [name for name, holds in kept.items() if not holds]


def measure(command, log, seconds, warmup, interval, limits, startup=1200):
    service = Service(command, log)
    try:
        service.listens(service.proxy, startup)
        service.listens(service.control, 60)
        load = Load(service.proxy, Origin().port)
        begin, samples, reloads = drive(service, load, seconds, interval)
        alive = service.running()
        time.sleep(min(2, interval))
        settled = service.resources() if service.running() else None
        status = service.end() if service.running() else service.process.returncode
    finally:
        service.kill()
    steady = [(sample["at"], sample["rss_bytes"]) for sample in samples if sample["at"] >= warmup]
    latency = sorted(taken for start, taken in load.samples if start - begin >= warmup)
    metrics = {
        "throughput": round(len(load.samples) / seconds, 2), "latency_p50": quantile(latency, 0.5),
        "latency_p95": quantile(latency, 0.95), "latency_p99": quantile(latency, 0.99),
        "rss_peak_bytes": max(sample["rss_peak_bytes"] for sample in samples),
        "rss_growth_bytes_per_hour": round(theil_sen(steady) * 3600),
        "gc_pause_p95_seconds": latency[-1] if latency else None, "error_count": len(load.errors),
    }
    return {
        "metrics": metrics, "broken_limits": verdict(metrics, limits, alive, status), "requests": len(load.samples),
        "aborted": load.aborted, "payload_bytes": load.bytes, "reloads": reloads, "exit_status": status, "settled": settled,
        "errors": load.errors[:20], "samples": samples,
    }


def main(argv=None):
    (workload,) = [item for item in load_workload_catalog()["workloads"] if item["id"] == WORKLOAD]
    envelope = workload["performance_envelope"]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=envelope["duration_seconds"])
    parser.add_argument("--warmup", type=float, default=envelope["warmup_seconds"])
    parser.add_argument("--interval", type=float, default=envelope["sample_interval_seconds"])
    parser.add_argument("service", nargs="+")
    options = parser.parse_args(argv)
    frozen = (options.seconds, options.warmup, options.interval) == (
        envelope["duration_seconds"], envelope["warmup_seconds"], envelope["sample_interval_seconds"],
    )
    with open(f"{options.report}.service.log", "wb") as log:
        result = measure(options.service, log, options.seconds, options.warmup, options.interval, envelope["acceptance"])
    report = {
        "schema": SCHEMA, "workload": WORKLOAD, "frozen_envelope": frozen, "command": options.service,
        "seconds": options.seconds, "warmup": options.warmup, "interval": options.interval,
        "machine": platform.platform(), "cpus": os.cpu_count(), **result,
    }
    options.report.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "samples"}, indent=1))
    return 1 if report["broken_limits"] else 0


if __name__ == "__main__":
    sys.exit(main())
