"""asyncio's socket addresses belong to the tuple that holds them.

Every transport asks for its socket name and its peer name, so a reference
that nobody owns would keep two host strings for each connection.
"""

import os
import subprocess

import pytest
from tests.owned_c_execution import run_c_build


PROBE = r"""
#include <arpa/inet.h>
#include <netinet/in.h>
#include <stdint.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

void *py_int_from_i64(int64_t value);
void *py_asyncio_fd_sockname(void *fd);
void *py_asyncio_fd_peername(void *fd);
void *PyTuple_GetItem(void *tuple, int64_t index);
int64_t PyTuple_Size(void *tuple);
const char *PyUnicode_AsUTF8(void *text);
int64_t PyLong_AsLong(void *value);
void py_incref(void *object);
void py_decref(void *object);

static int64_t references(void *object) { return *(int64_t *)object; }

/* The host string has one owner, the tuple, and dies with it. */
static int check(void *name, int port) {
    if (name == NULL || references(name) != 1 || PyTuple_Size(name) != 2) return 1;
    void *host = PyTuple_GetItem(name, 0);
    if (strcmp(PyUnicode_AsUTF8(host), "127.0.0.1") != 0) return 2;
    if (PyLong_AsLong(PyTuple_GetItem(name, 1)) != port) return 3;
    if (references(host) != 1) return 4;
    py_incref(host);
    py_decref(name);
    if (references(host) != 1) return 5;
    py_decref(host);
    return 0;
}

int main(void) {
    struct sockaddr_in address;
    socklen_t size = sizeof address;
    memset(&address, 0, sizeof address);
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int server = socket(AF_INET, SOCK_STREAM, 0), client = socket(AF_INET, SOCK_STREAM, 0);
    if (server < 0 || client < 0 || bind(server, (struct sockaddr *)&address, size) != 0
            || listen(server, 1) != 0 || getsockname(server, (struct sockaddr *)&address, &size) != 0
            || connect(client, (struct sockaddr *)&address, size) != 0) return 100;
    int port = ntohs(address.sin_port);
    int bad = check(py_asyncio_fd_sockname(py_int_from_i64(server)), port);
    if (bad != 0) return 10 + bad;
    bad = check(py_asyncio_fd_peername(py_int_from_i64(client)), port);
    if (bad != 0) return 20 + bad;
    void *none = py_asyncio_fd_peername(py_int_from_i64(server));  /* not connected */
    if (none == NULL || PyTuple_Size(none) != 0) return 30;
    close(client);
    close(server);
    return 0;
}
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a POSIX C compiler")
def test_socket_address_strings_have_one_owner(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "address.c", tmp_path / "address"
    source.write_text(PROBE)
    run_c_build([os.environ.get("CC", "cc"), "-std=c11", "-D_DEFAULT_SOURCE", "-D_DARWIN_C_SOURCE",
                    str(source), str(pcc_runtime_archive), "-lm", "-o", str(binary)], check=True, timeout=60)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")
