"""Ranking of the models screen: the disk first, outdated models marked, downloads that fit this PC well."""

from pathlib import Path

import pytest

import core
import shelf

HW = {"ram_gib": 32, "cores": 8, "threads": 16, "gpus": [], "cuda": None}


@pytest.mark.parametrize(
    "name, others, expected",
    [
        ("Qwen3.8-35B-A3B-Q4_K_M.gguf", ["Qwen4-35B-A3B-Q4_K_M.gguf"], "Qwen4-35B-A3B-Q4_K_M.gguf"),
        # A newer model much smaller is no replacement.
        ("Qwen3.8-35B-A3B-Q4_K_M.gguf", ["Qwen3.5-4B-Q4_K_M.gguf"], None),
        # Another family is no replacement either.
        ("gpt-oss-20b-MXFP4.gguf", ["gemma-4-26B-A4B-it-Q4_0.gguf"], None),
        ("gemma-3-1b-it-Q4_K_M.gguf", ["gemma-4-E2B-it-Q4_0.gguf"], "gemma-4-E2B-it-Q4_0.gguf"),
        # Nor a newer one much larger.
        ("Qwen3.5-4B-Q4_K_M.gguf", ["Qwen4-35B-A3B-Q4_K_M.gguf"], None),
        # The same release in another quantization is not outdated.
        ("Qwen4-35B-A3B-Q4_K_M.gguf", ["Qwen4-35B-A3B-GSQ-RCO-Q3_K.gguf"], None),
        ("mystery.gguf", ["Qwen4-35B-A3B-Q4_K_M.gguf"], None),
    ],
)
def test_newer(name, others, expected):
    found = shelf.newer(Path(name), [Path(name), *map(Path, others)])
    assert (found.name if found else None) == expected


def test_offer_puts_the_disk_first_and_fills_up_to_ten(monkeypatch, tmp_path):
    def model(name, mib):
        p = tmp_path / name
        p.write_bytes(b"\0" * mib)
        return p

    old = model("Qwen3.8-35B-A3B-Q4_K_M.gguf", 3)
    new = model("Qwen4-35B-A3B-Q4_K_M.gguf", 2)
    monkeypatch.setattr(core, "models", lambda: [old, new])
    monkeypatch.setattr(core, "model_size", lambda p: {old: 20, new: 30}[p] * 2**30)
    catalog = [
        {"file": f"c{g}.gguf", "gib": g, "active_gib": 1, "repo": "r/r", "note": ""} for g in (1, 6, 12, 14, 16, 18)
    ]
    best = catalog[3]
    monkeypatch.setattr(shelf.hardware, "recommend", lambda hw, b: ([(e, True, True, "") for e in catalog], best))
    monkeypatch.setattr(shelf, "provision_local", lambda e: None)
    extra = [{"file": f"g{g}.gguf", "gib": g, "active_gib": 1, "repo": "ggml-org/x", "note": ""} for g in (2, 5, 7)]
    extra.append(dict(catalog[2]))  # the same file from two sources is listed once
    got_best, best_path, here, outdated, missing = shelf.offer(HW, "cpu", extra)
    assert got_best is best and best_path is None
    assert here == [new, old] and outdated == {old: new, new: None}
    names = [e["file"] for e in missing]
    assert names[0] == "c14.gguf"  # the recommended one first
    assert "c1.gguf" not in names and "g2.gguf" not in names  # far below the best
    assert len(names) == len(set(names)) and len(here) + len(missing) <= shelf.TOP


def test_cache_is_kept_a_day(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "HOME", tmp_path)
    calls = []
    monkeypatch.setattr(shelf, "ggml_org", lambda: calls.append(1) or [{"file": "a.gguf", "gib": 1}])
    shelf.refresh()
    shelf.refresh()
    assert calls == [1] and shelf.cached() == [{"file": "a.gguf", "gib": 1}]


def test_no_network_keeps_the_old_list(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "HOME", tmp_path)

    def offline():
        raise OSError("no network")

    monkeypatch.setattr(shelf, "ggml_org", offline)
    shelf.refresh()
    assert shelf.cached() == [] and not (tmp_path / "ggml-org.json").exists()
