"""The recommended model by hardware: the ISTA Q3_K up to 32 GB of video memory, Qwen4 Q4_K_M only where all of it
fits in video memory."""

import pytest

import hardware


def pc(vram_gib, ram_gib):
    gpus = [{"vendor": "NVIDIA", "name": "x", "vram_mib": vram_gib * 1024, "integrated": False}] if vram_gib else []
    return {"gpus": gpus, "cuda": [13, 5] if vram_gib else None, "ram_gib": ram_gib, "cores": 16, "threads": 32}


@pytest.mark.parametrize(
    "vram, ram, file",
    [
        (0, 16, "gemma-4-E4B-it-Q4_0.gguf"),
        (8, 32, "Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf"),
        (24, 64, "Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf"),
        (32, 64, "Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf"),
        (48, 128, "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf"),
    ],
)
def test_recommended_by_hardware(vram, ram, file):
    backend = "cuda" if vram else "cpu"
    assert hardware.recommend(pc(vram, ram), backend)[1]["file"] == file


@pytest.mark.parametrize(
    "ram, mib", [(8, 512), (16, 1024), (31.7, 1984), (32, 2048), (64, 4096), (128, None), (0, None)]
)
def test_prompt_cache_follows_ram(ram, mib):
    assert hardware.cache_ram(ram) == (mib or None)


def test_a_niche_security_model_is_never_recommended_or_offered():
    import shelf

    wrn = next(e for e in hardware.CATALOG if e.get("niche") == "security")
    # A tiny PC where the 4 GB model would otherwise win by size: still not the default.
    assert hardware.recommend(pc(0, 8), "cpu")[1] is not wrn
    assert hardware.recommend(pc(8, 32), "cuda")[1] is not wrn
    offered = shelf.offer(pc(8, 32), "cuda")[4]
    assert all(e.get("niche") != "security" for e in offered)


@pytest.mark.parametrize(
    "vram, ram, model_gib, ctx",
    [
        (0, 8, 2.6, 24576),  # 8 GB, no GPU, a small model: OpenCode needs 24K, and it fits.
        (8, 32, 20.0, 32768),  # room to spare: the full window.
        (0, 8, 3.5, 8192),  # the model leaves little: a small window, OpenCode is out of reach.
    ],
)
def test_profile_gives_opencode_at_least_24k_where_it_fits(vram, ram, model_gib, ctx):
    backend = "cuda" if vram else "cpu"
    args = hardware.profile(pc(vram, ram), backend, model_gib)[1]
    assert args[args.index("-c") + 1] == str(ctx)
