"""Photos without the background: rembg's steps around a model, the files beside the photos, the licence of RMBG 2.0
named before its download."""

import types

import numpy as np
import pytest
from PIL import Image

import console
import cutout


class Model:
    """A model that sees the left half of the picture as the object."""

    def __init__(self):
        self.inputs = []

    def get_inputs(self):
        return [types.SimpleNamespace(name="pixel_values")]

    def run(self, outputs, feed):
        self.inputs.append(feed["pixel_values"])
        out = np.full((1, 1, cutout.SIDE, cutout.SIDE), -8.0, dtype=np.float32)
        out[..., : cutout.SIDE // 2] = 8.0
        return [out]


def test_photos_of_a_folder_skip_the_results(tmp_path):
    for name in ["a.jpg", "b.PNG", "notes.txt", "a-no-bg.png"]:
        (tmp_path / name).write_bytes(b"x")
    assert [p.name for p in cutout.photos(tmp_path)] == ["a.jpg", "b.PNG"]
    assert cutout.photos(tmp_path / "a.jpg") == [tmp_path / "a.jpg"]
    assert cutout.photos(tmp_path / "notes.txt") == [] and cutout.photos(tmp_path / "gone") == []


def test_a_result_never_replaces_a_file(tmp_path):
    photo = tmp_path / "cat.jpg"
    assert cutout.target(photo).name == "cat-no-bg.png"
    (tmp_path / "cat-no-bg.png").write_bytes(b"x")
    assert cutout.target(photo).name == "cat-no-bg-2.png"


def test_the_object_stays_and_the_background_goes(tmp_path):
    photo = tmp_path / "p.png"
    Image.new("RGB", (200, 100), (200, 30, 30)).save(photo)
    model = Model()
    [out] = cutout.remove([photo], "birefnet", lambda m: None, model)
    assert out == tmp_path / "p-no-bg.png" and photo.exists()
    with Image.open(out) as img:
        assert img.mode == "RGBA" and img.size == (200, 100)
        assert img.getpixel((20, 50)) == (200, 30, 30, 255) and img.getpixel((180, 50))[3] == 0
    # rembg's input: 1024×1024, scaled by the brightest value, then mean and std.
    x = model.inputs[0]
    assert x.shape == (1, 3, 1024, 1024) and x.dtype == np.float32
    assert x[0, 0, 0, 0] == pytest.approx((1.0 - 0.485) / 0.229)


def test_mask_like_rembg():
    raw = np.array([[[[0.0, 2.0], [4.0, 4.0]]]], dtype=np.float32)
    plain = np.asarray(cutout.mask(raw, (2, 2), sigmoid=False))
    assert plain.tolist() == [[0, 127], [255, 255]]
    flat = np.asarray(cutout.mask(np.zeros((1, 1, 2, 2), dtype=np.float32), (2, 2), sigmoid=True))
    assert flat.max() == 0


def test_ready_only_when_whole(monkeypatch, tmp_path):
    monkeypatch.setattr(cutout, "folder", lambda: tmp_path)
    monkeypatch.setitem(cutout.MODELS["birefnet"], "size", 3)
    assert not cutout.ready("birefnet")
    (tmp_path / cutout.MODELS["birefnet"]["file"]).write_bytes(b"ab")
    assert not cutout.ready("birefnet")
    (tmp_path / cutout.MODELS["birefnet"]["file"]).write_bytes(b"abc")
    assert cutout.ready("birefnet")


def test_both_models_are_pinned():
    for m in cutout.MODELS.values():
        assert len(m["sha256"]) == 64 and m["size"] > 100 * 2**20


@pytest.fixture
def screen(monkeypatch, tmp_path):
    (tmp_path / "p.jpg").write_bytes(b"x")
    said, asked = [], []
    monkeypatch.setattr(console, "say", lambda text="": said.append(text))
    monkeypatch.setattr(cutout, "ready", lambda key: False)
    monkeypatch.setattr(cutout, "fetch", lambda key, report: pytest.fail("downloaded"))
    monkeypatch.setattr(console.ui, "confirm", lambda text, default=False: asked.append(text) or False)
    server = types.SimpleNamespace(alive=lambda: True)
    session = types.SimpleNamespace(server=server, stopped=[], stop=lambda: session.stopped.append(1))
    return types.SimpleNamespace(folder=tmp_path, said=said, asked=asked, session=session)


def answers(monkeypatch, *values, model=0):
    """The photo path and the folder typed; the model picked with the arrows (0 RMBG 2.0, 1 BiRefNet lite)."""
    it = iter(values)
    monkeypatch.setattr(console, "ask", lambda prompt="": next(it))
    monkeypatch.setattr(console.ui, "choose", lambda *a, **k: ("take", model))


def test_the_licence_comes_before_the_download_of_rmbg(monkeypatch, screen):
    answers(monkeypatch, str(screen.folder), "")
    assert console.photo(screen.session) is None
    assert any("CC BY-NC" in s for s in screen.said) and "RMBG 2.0" in screen.asked[0]


def test_back_from_the_model_list(monkeypatch, screen):
    answers(monkeypatch, str(screen.folder))
    monkeypatch.setattr(console.ui, "choose", lambda *a, **k: ("back", 0))
    assert console.photo(screen.session) is None and screen.asked == []


def test_the_free_model_on_2(monkeypatch, screen):
    answers(monkeypatch, str(screen.folder), "", model=1)
    assert console.photo(screen.session) is None
    assert not any("CC BY-NC" in s for s in screen.said) and "BiRefNet lite" in screen.asked[0]


def test_back_and_no_photos(monkeypatch, screen):
    answers(monkeypatch, "")
    assert console.photo(screen.session) is None
    answers(monkeypatch, str(screen.folder / "gone"))
    assert "gone" in console.photo(screen.session)


def test_the_chat_model_can_make_room(monkeypatch, screen):
    monkeypatch.setattr(cutout, "ready", lambda key: True)
    monkeypatch.setattr(console.psutil, "virtual_memory", lambda: types.SimpleNamespace(available=3 * 2**30))
    monkeypatch.setattr(console.ui, "confirm", lambda text, default=False: screen.asked.append(text) or True)
    done = []
    monkeypatch.setattr(cutout, "remove", lambda files, key, report, folder: done.append(files) or files)
    answers(monkeypatch, str(screen.folder), "")
    assert "1" in console.photo(screen.session)
    assert screen.session.stopped == [1] and "7" in screen.asked[0]
    assert any("3.0" in s.replace(",", ".") for s in screen.said) and done == [[screen.folder / "p.jpg"]]


@pytest.mark.parametrize("typed, where", [("", "без фона"), ("out", "out")])
def test_the_photos_go_into_their_own_folder(monkeypatch, screen, typed, where):
    monkeypatch.setattr(cutout, "ready", lambda key: True)
    monkeypatch.setattr(console.psutil, "virtual_memory", lambda: types.SimpleNamespace(available=64 * 2**30))
    folders = []
    monkeypatch.setattr(cutout, "remove", lambda files, key, report, folder: folders.append(folder) or files)
    answers(monkeypatch, str(screen.folder / "p.jpg"), str(screen.folder / typed) if typed else "")
    assert str(screen.folder / where) in console.photo(screen.session) and folders == [screen.folder / where]


def test_the_result_lands_in_the_folder_and_never_replaces_a_file(tmp_path):
    photo = tmp_path / "p.jpg"
    assert cutout.target(photo) == tmp_path / "p-no-bg.png"
    out = tmp_path / "без фона"
    out.mkdir()
    (out / "p-no-bg.png").write_bytes(b"x")
    assert cutout.target(photo, out) == out / "p-no-bg-2.png"
