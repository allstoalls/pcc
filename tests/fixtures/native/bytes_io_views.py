"""The view of BytesIO.getbuffer(), which can outlive the object."""
import io


def view():
    return io.BytesIO(b"abc").getbuffer()


kept = view()
print(bytes(kept), kept.nbytes)
del kept
stream = io.BytesIO(b"abc")
inner = stream.getbuffer()
for action in (stream.close, lambda: stream.truncate(1), lambda: stream.write(b"longer")):
    try:
        print(action())
    except BufferError as error:
        print(error, stream.closed)
inner[0] = 120
inner.release()
print(stream.getvalue(), stream.close(), stream.closed)
