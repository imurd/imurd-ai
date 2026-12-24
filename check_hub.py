import check_support

check_support.isolate()
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hub
import hardware
import updates
import system

GIB = hardware.GIB
SEARCH = [
    dict(
        id="unsloth/Small-4B-GGUF",
        gated=False,
        downloads=5000,
        pipeline_tag="image-text-to-text",
        cardData=dict(license="apache-2.0"),
        gguf=dict(total=4.2e9, architecture="qwen35", chat_template="x" * 5000),
    ),
    dict(id="someone/Odd-7B-GGUF", gated=False, downloads=9000, gguf=dict(total=7e9, architecture="llama")),
    dict(
        id="bartowski/Big-35B-A3B-GGUF",
        gated=False,
        downloads=3000,
        cardData=dict(license="other", license_name="qwen-community"),
        gguf=dict(total=35e9, architecture="newarch"),
    ),
    dict(id="google/Closed-1B-GGUF", gated="manual", downloads=100, gguf=dict(total=1e9, architecture="gemma4")),
    dict(id="../evil", downloads=1),
]


def tree(repo):
    files = {
        "unsloth/Small-4B-GGUF": [
            ("Small-4B-Q8_0.gguf", 4.5),
            ("Small-4B-Q4_K_M.gguf", 2.6),
            ("Small-4B-IQ2_M.gguf", 1.5),
            ("Small-4B-BF16.gguf", 8.4),
            ("mmproj-F16.gguf", 0.6),
            ("mmproj-BF16.gguf", 0.6),
            ("Q8_0/Small-4B-Q8_0-00001-of-00002.gguf", 2.3),
            ("README.md", 0),
            ("Q6_K/Small-4B-Q6_K-00001-of-00002.gguf", 1.6),
            ("Q6_K/Small-4B-Q6_K-00002-of-00002.gguf", 1.6),
        ],
        "google/Closed-1B-GGUF": [],
        "bartowski/Big-35B-A3B-GGUF": [
            ("Big-35B-A3B-Q4_K_M.gguf", 20.0),
            ("Big-35B-A3B-IQ2_M.gguf", 11.0),
            ("sub/Big-35B-A3B-Q3_K_M.gguf", 15.0),
        ],
        # ISTA-DASLab: every quantization is part 1 of 2, the n-gram table is kept once in ngram/.
        "ISTA/Big-35B-A3B-GGUF": [
            ("Big-35B-A3B-Q3_K-00001-of-00002.gguf", 15.0),
            ("Big-35B-A3B-IQ2_S-00001-of-00002.gguf", 12.0),
            ("ngram/Big-35B-A3B-ngram-Q8_0.gguf", 20.0),
            ("ngram/Big-35B-A3B-ngram-BF16.gguf", 40.0),
        ],
    }[repo]
    out = [dict(type="directory", path="Q8_0", size=0)]
    for path, gib in files:
        out.append(
            dict(
                type="file",
                path=path,
                size=int(gib * GIB) if not gib else 1000,
                **({"lfs": dict(oid="a" * 64, size=int(gib * GIB))} if gib else {}),
            )
        )
    return out


def fake_info(url):
    if url.startswith(hub.API + "?"):
        return SEARCH
    repo = url[len(hub.API) + 1 :].split("/tree/")[0].replace("%2F", "/")
    return tree(repo)


with patch.object(updates, "info", side_effect=fake_info) as info:
    rows = hub.search("x")
    assert [r["id"] for r in rows] == [
        "unsloth/Small-4B-GGUF",
        "bartowski/Big-35B-A3B-GGUF",
        "google/Closed-1B-GGUF",
    ], rows
    url = info.call_args[0][0]
    assert "filter=gguf" in url and "search=x" in url and "expand%5B%5D=gguf" in url, url
    assert [r["id"] for r in hub.search("", trusted=False)] == [
        "unsloth/Small-4B-GGUF",
        "someone/Odd-7B-GGUF",
        "bartowski/Big-35B-A3B-GGUF",
        "google/Closed-1B-GGUF",
    ]
    small, big, closed = rows
    assert (
        small["vision"]
        and small["license"] == "apache-2.0"
        and round(small["params"], 1) == 4.2
        and closed["gated"]
        and big["license"] == "qwen-community"
    )
    files = hub.files("unsloth/Small-4B-GGUF", small["params"])
    assert [e["file"] for e in files] == [
        "Small-4B-IQ2_M.gguf",
        "Small-4B-Q4_K_M.gguf",
        "Q6_K/Small-4B-Q6_K-00001-of-00002.gguf",
        "Small-4B-Q8_0.gguf",
    ], files
    # A split model is one entry with all its parts, a part missing leaves it out (Q8_0); each gets the F16 projector.
    split = files[2]
    assert (
        split["parts"] == ["Q6_K/Small-4B-Q6_K-00001-of-00002.gguf", "Q6_K/Small-4B-Q6_K-00002-of-00002.gguf"]
        and abs(split["gib"] - 3.8) < 0.01
    ), split
    assert (
        all(e["mmproj"] == "mmproj-F16.gguf" for e in files)
        and "картинки" in files[0]["note"]
        and "частей: 2" in split["note"]
    ), files
    assert (
        hub.default(files)["file"] == "Small-4B-Q4_K_M.gguf"
        and abs(files[0]["gib"] - files[0]["active_gib"] - 0.6) < 0.01
    )  # the projector takes memory, not speed
    moe = hub.files("bartowski/Big-35B-A3B-GGUF", big["params"])
    assert [e["file"] for e in moe] == [
        "Big-35B-A3B-IQ2_M.gguf",
        "sub/Big-35B-A3B-Q3_K_M.gguf",
        "Big-35B-A3B-Q4_K_M.gguf",
    ], moe
    assert (
        all(e["mmproj"] is None for e in moe)
        and abs(moe[-1]["active_gib"] - 20 * 3 / 35) < 0.01
        and "обычный" in moe[-1]["note"]
    ), moe[-1]
    shared = hub.files("ISTA/Big-35B-A3B-GGUF", 35)
    assert [e["file"] for e in shared] == [
        "Big-35B-A3B-IQ2_S-00001-of-00002.gguf",
        "Big-35B-A3B-Q3_K-00001-of-00002.gguf",
    ], shared
    q3 = shared[1]
    assert (
        q3["parts"] == ["Big-35B-A3B-Q3_K-00001-of-00002.gguf", "ngram/Big-35B-A3B-ngram-Q8_0.gguf"]
        and abs(q3["gib"] - 35) < 0.01
    ), q3
    assert (
        q3["saved"] == ["Big-35B-A3B-Q3_K-00001-of-00002.gguf", "Big-35B-A3B-Q3_K-00002-of-00002.gguf"]
        and abs(q3["active_gib"] - 15 * 3 / 35) < 0.01
    ), q3
    assert "saved" not in moe[0] and "saved" not in split
    try:
        hub.files("../x")
        raise AssertionError("bad repo accepted")
    except ValueError:
        pass
assert (
    hub.quant("a-Q4_K_M.gguf")[0] == "Q4_K_M"
    and hub.quant("a-IQ2_M.gguf")[0] == "IQ2_M"
    and hub.quant("model.gguf") == ("", "")
)

HW = dict(gpus=[], cuda=None, ram_gib=16.0, cores=4, threads=8, arch="amd64")
lines = hub.card(small, files[1], HW, "cpu")
text = "\n".join(lines)
assert (
    "Подходит: чат" in text
    and "На этом ПК: подходит" in text
    and "Q4_K_M" in text
    and "картинки" in text
    and "apache-2.0" in text
), text
text = "\n".join(hub.card(big, moe[-1], HW, "cpu"))
assert "MoE" in text and "не поместится" in text, text
assert "входа" in "\n".join(hub.card(closed)) and "проверенных" in "\n".join(
    hub.card(dict(id="someone/x", params=None))
)

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    lib = d / ("llama.dll" if system.WINDOWS else "libllama.so")
    lib.write_bytes(b"xx\0qwen35\0llama\0yy")
    assert (
        hub.known(d, "qwen35") is True
        and hub.known(d, "qwen") is False
        and hub.known(d, "") is None
        and hub.known(None, "x") is None
    )
    # A file in a subfolder of the repository downloads into the same subfolder.
    with (
        patch.object(updates, "remote", return_value=("b" * 40, "c" * 64, 10)),
        patch.object(updates, "place", side_effect=lambda *a: a[6]) as place,
    ):
        assert (
            updates.fetch_model(d, "bartowski/Big-35B-A3B-GGUF", "sub/Big-35B-A3B-Q3_K_M.gguf", print)
            .as_posix()
            .endswith("snapshots/" + "b" * 40 + "/sub/Big-35B-A3B-Q3_K_M.gguf")
        )
        # The shared n-gram table lands beside part 1 under the name of part 2.
        assert (
            updates.fetch_model(
                d,
                "ISTA/Big-35B-A3B-GGUF",
                "ngram/Big-35B-A3B-ngram-Q8_0.gguf",
                print,
                "Big-35B-A3B-Q3_K-00002-of-00002.gguf",
            )
            .as_posix()
            .endswith("snapshots/" + "b" * 40 + "/Big-35B-A3B-Q3_K-00002-of-00002.gguf")
        )
        try:
            updates.fetch_model(d, "a/b", "x.gguf", print, "../y.gguf")
            raise AssertionError("bad save_as")
        except ValueError:
            pass
        for bad in ("../x.gguf", "sub/../x.gguf", "x.bin"):
            try:
                updates.fetch_model(d, "a/b", bad, print)
                raise AssertionError(bad)
            except ValueError:
                pass


print("hub PASS")
