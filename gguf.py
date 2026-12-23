"""Tensor sizes from a GGUF header without loading the model. llama.cpp reads some tensors from disk on demand
(--lazy-mode auto): the per-layer embeddings of Gemma 3n/4 E-models and the n-gram table of Qwen4. They take disk
space but almost no memory, so the memory a model needs is its size without them."""

import struct
from pathlib import Path

# Tensors llama.cpp reads row by row from the file instead of keeping them in memory.
LAZY = ("per_layer_token_embd.weight",)
SCALARS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
# The header of a split part with tensors is small; a whole single file starts with its tokenizer, a few MiB.
LIMIT = 64 * 2**20


class Short(Exception):
    """The bytes read so far end inside the header."""


def tensors(data, file_size):
    """{name: bytes} of the tensors in one GGUF file whose header is in data (the first bytes of the file)."""
    pos = 0

    def take(n):
        nonlocal pos
        if pos + n > len(data):
            raise Short()
        pos += n
        return data[pos - n : pos]

    def num(fmt):
        return struct.unpack("<" + fmt, take(struct.calcsize(fmt)))[0]

    def string():
        return take(num("Q")).decode("utf8", "replace")

    def skip(kind):
        if kind == 8:
            take(num("Q"))
        elif kind == 9:
            inner, count = num("I"), num("Q")
            if inner in SCALARS:
                take(struct.calcsize(SCALARS[inner]) * count)
            else:
                for _ in range(count):
                    skip(inner)
        elif kind in SCALARS:
            take(struct.calcsize(SCALARS[kind]))
        else:
            raise ValueError("GGUF")

    if take(4) != b"GGUF":
        raise ValueError("GGUF")
    version, count, keys = num("I"), num("Q"), num("Q")
    if version < 2 or count > 10**6 or keys > 10**6:
        raise ValueError("GGUF")
    alignment = 32
    for _ in range(keys):
        key = string()
        kind = num("I")
        if key == "general.alignment" and kind == 4:
            alignment = num("I")
        else:
            skip(kind)
    infos = []
    for _ in range(count):
        name = string()
        take(8 * num("I"))
        num("I")
        infos.append((num("Q"), name))
    start = -(-pos // alignment) * alignment
    infos.sort()
    ends = [o for o, _ in infos[1:]] + [file_size - start]
    return {name: end - offset for (offset, name), end in zip(infos, ends, strict=False)}


def read_header(read, file_size):
    """tensors() of a file read through read(count) -> its first count bytes, growing until the header fits."""
    n = 2**20
    while True:
        try:
            return tensors(read(min(n, file_size)), file_size)
        except Short:
            if n >= min(LIMIT, file_size):
                raise ValueError("GGUF header too large") from None
            n *= 4


def lazy_bytes(sizes):
    return sum(v for k, v in sizes.items() if k in LAZY)


def remote_lazy(url, file_size, open_url):
    """lazy_bytes() of a file on a server, reading only its header: one request, stopped once the header is complete."""
    with open_url(url, min(LIMIT, file_size)) as response:
        data = b""
        step = 2**18
        while True:
            chunk = response.read(step)
            if not chunk:
                raise ValueError("GGUF header too large")
            data += chunk
            try:
                return lazy_bytes(tensors(data, file_size))
            except Short:
                step = min(step * 2, 8 * 2**20)


def local_lazy(paths):
    """Bytes of the on-demand tensors in the files of one local model; 0 when a header cannot be read."""
    total = 0
    for p in paths:
        p = Path(p)
        try:
            with p.open("rb") as f:
                total += lazy_bytes(read_header(lambda n: (f.seek(0), f.read(n))[1], p.stat().st_size))
        except (OSError, ValueError):
            return 0
    return total
