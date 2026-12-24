import wave, io, struct
b = io.BytesIO()
with wave.open(b, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(8000)
    w.writeframes(struct.pack("<8h", *range(8))); print(w.tell(), w.getnchannels(), w.getframerate())
data = b.getvalue(); print(data[:44])
with wave.open(io.BytesIO(data)) as r:
    print(r.getparams(), r.readframes(2), r.tell(), r.readframes(9)); r.rewind(); r.setpos(1); print(r.readframes(1))
    try: r.setpos(100)
    except wave.Error as e: print(e)
try: wave.open(io.BytesIO(b"RIFFxxxx"))
except (EOFError, wave.Error) as e: print(type(e).__name__, e)
