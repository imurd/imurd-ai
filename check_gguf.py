import check_support
import io, struct, tempfile
from pathlib import Path
import gguf, hardware


def build(tensors, meta_bytes=0):
    """A GGUF file: a string key of meta_bytes (like a tokenizer) and tensors [(name, data bytes)], aligned to 32."""
    s = lambda t: struct.pack("<Q", len(t)) + t.encode()
    out = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), 2)
    out += s("general.alignment") + struct.pack("<II", 4, 32)
    out += s("tokenizer.ggml.big") + struct.pack("<I", 8) + s("x" * meta_bytes)
    offset = 0
    for name, size in tensors:
        out += s(name) + struct.pack("<I", 1) + struct.pack("<Q", size) + struct.pack("<IQ", 0, offset)
        offset += -(-size // 32) * 32
    out += b"\0" * (-len(out) % 32)
    for _, size in tensors:
        out += b"\1" * size + b"\0" * (-size % 32)
    return out


def main():
    data = build(
        [("blk.0.attn.weight", 100), ("per_layer_token_embd.weight", 5000), ("output.weight", 64)], meta_bytes=600000
    )
    sizes = gguf.tensors(data, len(data))
    # Sizes come from the offsets, padding included: the last tensor runs to the end of the file.
    assert sizes == {"blk.0.attn.weight": 128, "per_layer_token_embd.weight": 5024, "output.weight": 64}, sizes
    try:
        gguf.tensors(data[:1000], len(data))
        raise AssertionError("a cut header must ask for more bytes")
    except gguf.Short:
        pass
    assert gguf.lazy_bytes(sizes) == 5024
    # The header is longer than the first read: the reader grows until it fits.
    assert gguf.lazy_bytes(gguf.read_header(lambda n: data[:n], len(data))) == 5024
    opened = []

    def open_url(url, count):
        opened.append(count)
        return io.BytesIO(data[:count])

    assert gguf.remote_lazy("http://x/a.gguf", len(data), open_url) == 5024 and len(opened) == 1
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "m-00001-of-00002.gguf", Path(d) / "m-00002-of-00002.gguf"
        a.write_bytes(build([], meta_bytes=2000000))
        b.write_bytes(data)
        assert gguf.local_lazy([a, b]) == 5024
        b.write_bytes(b"not a gguf")
        assert gguf.local_lazy([a, b]) == 0
    # Memory counts the model without its on-demand table.
    entry = dict(gib=30.6, lazy_gib=10.7, active_gib=1.8)
    assert abs(hardware.resident(entry) - 19.9) < 1e-9 and hardware.resident(dict(gib=5)) == 5
    hw = dict(
        ram_gib=24,
        cores=8,
        threads=16,
        gpus=[dict(name="GPU", vendor="NVIDIA", vram_mib=8192, integrated=False)],
        cuda=(13, 5),
    )
    assert hardware.rate(entry, hw, "cuda-13.5")[0] and not hardware.rate(dict(entry, lazy_gib=0), hw, "cuda-13.5")[0]
    print("gguf PASS")
    mtp()


def mtp():
    """The MTP layer is found inside the model (blk.N.nextn.*) or as an mtp-*.gguf beside it, and is used only when asked."""
    import core

    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        inside = d / "a" / "Inside-Q3_K-00001-of-00002.gguf"
        inside.parent.mkdir()
        inside.write_bytes(build([("blk.0.attn.weight", 64), ("blk.40.nextn.eh_proj.weight", 64)]))
        (d / "a" / "Inside-Q3_K-00002-of-00002.gguf").write_bytes(build([("per_layer_token_embd.weight", 64)]))
        beside = d / "b" / "Beside-Q4_K_M.gguf"
        beside.parent.mkdir()
        beside.write_bytes(build([("blk.0.attn.weight", 64)]))
        for q in ("BF16", "Q8_0", "Q4_0"):
            (d / "b" / f"mtp-Beside-{q}.gguf").write_bytes(build([("blk.40.nextn.eh_proj.weight", 64)]))
        plain = d / "c" / "Plain-Q4_K_M.gguf"
        plain.parent.mkdir()
        plain.write_bytes(build([("blk.0.attn.weight", 64)]))
        # Two models in one folder: the sidecar could belong to either, so it is not used.
        (d / "c" / "Other-Q4_K_M.gguf").write_bytes(build([]))
        (d / "c" / "mtp-Other-Q8_0.gguf").write_bytes(build([]))
        assert core.drafter(inside) == ("embedded", None)
        assert core.drafter(beside) == ("sidecar", d / "b" / "mtp-Beside-Q8_0.gguf"), core.drafter(beside)
        assert core.drafter(plain) is None and core.drafter(d / "missing.gguf") is None
        saved = dict(core.CFG)
        try:
            core.CFG["mtp"] = False
            core.CFG["ngram"] = False
            assert core.speculation(inside, []) == []
            core.CFG.pop("ngram")
            # N-gram drafting needs no layer: every model gets it, alone or after MTP.
            assert core.speculation(inside, []) == ["--spec-type", "ngram-mod"] == core.speculation(plain, [])
            # On by default: no "mtp" in settings.json drafts too.
            core.CFG.pop("mtp", None)
            assert core.speculation(inside, ["-c", "4096"]) == [
                "--spec-type",
                "draft-mtp,ngram-mod",
                "--spec-draft-n-max",
                "3",
            ]
            core.CFG["mtp_draft"] = 2
            core.CFG["ngram"] = False
            assert core.speculation(beside, []) == [
                "--spec-type",
                "draft-mtp",
                "--spec-draft-n-max",
                "2",
                "--model-draft",
                str(d / "b" / "mtp-Beside-Q8_0.gguf"),
            ]
            assert core.speculation(plain, []) == [] and core.speculation(inside, ["--spec-type", "none"]) == []
        finally:
            core.CFG.clear()
            core.CFG.update(saved)
    print("mtp PASS")


if __name__ == "__main__":
    main()
