"""Decodes the snappy block format, which GitHub uses for the attestation bundles it stores.

Python has no snappy codec, and the index check must run with the standard library alone.
"""


class SnappyError(Exception):
    pass


def decode(data: bytes) -> bytes:
    size, i = varint(data)
    out = bytearray()
    while i < len(data):
        tag = data[i]
        i += 1
        kind = tag & 3
        if kind == 0:
            n = tag >> 2
            if n >= 60:
                width = n - 59
                n = int.from_bytes(data[i:i + width], "little")
                i += width
            out += data[i:i + n + 1]
            i += n + 1
            continue
        if kind == 1:
            n, offset = (tag >> 2 & 7) + 4, (tag >> 5) << 8 | data[i]
            i += 1
        else:
            width = 2 if kind == 2 else 4
            n, offset = (tag >> 2) + 1, int.from_bytes(data[i:i + width], "little")
            i += width
        if not 0 < offset <= len(out):
            raise SnappyError("a copy points outside the decoded data")
        for _ in range(n):
            out.append(out[-offset])
        if len(out) > size:
            raise SnappyError("the data is longer than its header says")
    if len(out) != size:
        raise SnappyError("the data is shorter than its header says")
    return bytes(out)


def varint(data: bytes) -> tuple[int, int]:
    value = 0
    for i, byte in enumerate(data[:5]):
        value |= (byte & 0x7F) << 7 * i
        if byte < 0x80:
            return value, i + 1
    raise SnappyError("the length header is not valid")
