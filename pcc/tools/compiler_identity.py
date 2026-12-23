"""Content identity of the running native compiler without its source tree."""

import hashlib
import os

# The ELF and PE linkers end an image of this size, in practice a compiler,
# with its own SHA-256. A compiler of 285 MB took five seconds to hash itself
# at the start of every C compile.
SEALED_IMAGE_BYTES = 64 * 1024 * 1024
_SEAL = b"pcc.image-seal.sha256.v1\0\0\0\0\0\0\0\0"
_SEAL_BYTES = 64
_CHUNK_BYTES = 1048576


def image_seal(image, minimum: int = SEALED_IMAGE_BYTES) -> bytes:
    """What to write after a finished image: its SHA-256 if it is large."""
    if len(image) < minimum:
        return b""
    digest = hashlib.sha256()
    for offset in range(0, len(image), _CHUNK_BYTES):
        digest.update(bytes(image[offset:offset + _CHUNK_BYTES]))
    return _SEAL + digest.digest()


def native_executable_identity(path: str) -> str:
    """Use the kernel-validated Mach-O signature or the linker's seal, or hash
    the whole image.

    pcc's Mach-O UUID is fixed, so it is not a compiler identity. The embedded
    signature contains hashes of every executable page and is much smaller
    than a self-host image. This helper is for the running, immutable compiler;
    it is not a replacement for validating an arbitrary artifact's signature.
    """
    digest = hashlib.sha256()
    digest.update(b"pcc.running-compiler.v1\0")
    with open(path, "rb") as stream:
        header = stream.read(32)
        if len(header) == 32 and header[:4] == b"\xcf\xfa\xed\xfe":
            command_count = int.from_bytes(header[16:20], "little")
            command_bytes = int.from_bytes(header[20:24], "little")
            if command_bytes > 1048576:
                raise ValueError("compiler load commands exceed the identity bound")
            commands = stream.read(command_bytes)
            if len(commands) != command_bytes:
                raise ValueError("truncated compiler load commands")
            offset = 0
            signature_offset = 0
            signature_size = 0
            for _ in range(command_count):
                if offset + 8 > len(commands):
                    raise ValueError("truncated compiler load command")
                kind = int.from_bytes(commands[offset:offset + 4], "little")
                size = int.from_bytes(commands[offset + 4:offset + 8], "little")
                if size < 8 or offset + size > len(commands):
                    raise ValueError("invalid compiler load command size")
                if kind == 29:  # LC_CODE_SIGNATURE
                    if signature_offset or size != 16:
                        raise ValueError("invalid compiler signature command")
                    signature_offset = int.from_bytes(commands[offset + 8:offset + 12], "little")
                    signature_size = int.from_bytes(commands[offset + 12:offset + 16], "little")
                offset += size
            if offset != len(commands):
                raise ValueError("compiler load command count mismatch")
            if signature_offset:
                if signature_offset < 32 + command_bytes or not 20 <= signature_size <= 16777216:
                    raise ValueError("invalid compiler signature range")
                stream.seek(signature_offset)
                signature = stream.read(signature_size)
                if len(signature) != signature_size or stream.read(1):
                    raise ValueError("compiler signature does not end at the file boundary")
                if signature[:4] != b"\xfa\xde\x0c\xc0":
                    raise ValueError("invalid compiler signature magic")
                digest.update(signature)
                return digest.hexdigest()
        size = os.path.getsize(path)
        if size >= _SEAL_BYTES:
            stream.seek(size - _SEAL_BYTES)
            seal = stream.read(_SEAL_BYTES)
            if len(seal) == _SEAL_BYTES and seal[:32] == _SEAL:
                digest.update(seal)
                return digest.hexdigest()
        stream.seek(0)
        while True:
            chunk = stream.read(_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()
