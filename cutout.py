"""Photos without the background: the models of rembg (RMBG 2.0 of BRIA by default, BiRefNet lite) with rembg's own
steps, on onnxruntime, without rembg and its 345 MB of dependencies. Everything runs on this computer: the photos go
nowhere. The result is a PNG with a transparent background beside each photo, or a JPEG on a new background (a colour,
the photo's own background blurred, another picture); the photo itself does not change."""

import re
from pathlib import Path

import core
import updates
from i18n import tr

# The files rembg downloads itself, from its own release.
URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
MODELS = {
    # rembg's default. Its licence is CC BY-NC 4.0: the person is told before the download.
    "rmbg": dict(
        title="RMBG 2.0",
        file="bria-rmbg-2.0.onnx",
        sha256="5b486f08200f513f460da46dd701db5fbb47d79b4be4b708a19444bcd4e79958",
        size=1024331469,
        sigmoid=False,
        free=False,
        need_gib=7,
    ),
    "birefnet": dict(
        title="BiRefNet lite",
        file="BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx",
        # rembg pins only its MD5 (4fab47adc4ff364be1713e97b7e66334); this SHA-256 is of the same file.
        sha256="5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333",
        size=224005088,
        sigmoid=True,
        free=True,
        need_gib=6,
    ),
}
DEFAULT = "rmbg"
SIDE = 1024
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
PICTURES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
SUFFIX = "-no-bg"
# A photo on a new background: a JPEG, as shops and profiles take it.
NEW = "-new-bg"


def folder():
    return core.ROOT / "models" / "photo"


def path(key):
    return folder() / MODELS[key]["file"]


def ready(key):
    """Whether the model is on the disk whole. Its SHA-256 was checked while it downloaded."""
    p = path(key)
    return p.is_file() and p.stat().st_size == MODELS[key]["size"]


def fetch(key, report):
    """Downloads the model, checked by SHA-256; a broken download continues next time."""
    m = MODELS[key]
    target = path(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    updates.download(URL + m["file"], part, m["sha256"], m["size"], report)
    part.replace(target)
    return target


def photos(where):
    """The photos to process: the file, or the pictures of the folder without the results of earlier runs beside their
    photos. A folder of results alone (the folder "no background") gives them: they go on a new background."""
    where = Path(where)
    if where.is_file():
        return [where] if where.suffix.lower() in PICTURES else []
    if not where.is_dir():
        return []
    pictures = sorted(p for p in where.iterdir() if p.is_file() and p.suffix.lower() in PICTURES)
    stems = {p.stem.lower() for p in pictures}
    return [p for p in pictures if not (result(p) and base(p).lower() in stems)]


def result(photo):
    """Whether the file is a result of the program: name-no-bg.png, name-new-bg.jpg, name-no-bg-2.png and so on."""
    return re.search(f"({SUFFIX}|{NEW})(-\\d+)?$", photo.stem) is not None


def base(photo):
    """The name of the photo a result came from."""
    return re.sub(f"({SUFFIX}|{NEW})(-\\d+)?$", "", photo.stem)


def cut(photo):
    """Whether the picture already has a transparent background: a channel of transparency with some pixels see-through.
    Such a photo needs no model: its transparency is the mask."""
    from PIL import Image

    try:
        with Image.open(photo) as img:
            return ("A" in img.getbands() or "transparency" in img.info) and img.convert("RGBA").getchannel(
                "A"
            ).getextrema()[0] < 255
    except OSError:
        return False


def target(photo, folder=None, suffix=SUFFIX, ext=".png"):
    """photo-no-bg.png (or photo-new-bg.jpg) in folder, beside the photo without one; an existing file is never
    replaced."""
    folder = Path(folder) if folder else photo.parent
    # A result on a new background is named after the photo it came from: cat-new-bg.jpg, not cat-no-bg-new-bg.jpg.
    stem = base(photo)
    out = folder / (stem + suffix + ext)
    n = 2
    while out.exists():
        out = folder / f"{stem}{suffix}-{n}{ext}"
        n += 1
    return out


def color(text):
    """A colour typed by a person: #RRGGBB, RRGGBB, R,G,B or an English name (white, lightgray); None when it is not
    one."""
    from PIL import ImageColor

    text = text.strip()
    if len(text) == 6 and all(c in "0123456789abcdefABCDEF" for c in text):
        text = "#" + text
    if text.count(",") == 2:
        try:
            rgb = tuple(int(x) for x in text.split(","))
        except ValueError:
            return None
        return rgb if all(0 <= x <= 255 for x in rgb) else None
    try:
        return ImageColor.getrgb(text)[:3]
    except ValueError:
        return None


def backdrop(photo, size, background, mask=None):
    """The new background of a photo, of its size: ("color", (r, g, b)), ("blur", None) — the photo's own background
    blurred, or ("picture", path) — another picture filling the frame, cut to its proportions. mask: the object, white."""
    from PIL import Image, ImageOps

    kind, value = background
    if kind == "color":
        return Image.new("RGB", size, value)
    if kind == "blur":
        return blurred(photo.convert("RGB"), mask)
    with Image.open(value) as opened:
        return ImageOps.fit(ImageOps.exif_transpose(opened).convert("RGB"), size, Image.Resampling.LANCZOS)


def tensor(img):
    """rembg's normalize: LANCZOS to 1024×1024, scaled by the brightest value of the picture, then mean and std."""
    import numpy as np
    from PIL import Image

    im = img.convert("RGB").resize((SIDE, SIDE), Image.Resampling.LANCZOS)
    pixels = np.asarray(im)
    levels = np.arange(256, dtype=np.float64) / max(pixels.max(), 1e-6)
    out = np.empty((1, 3, SIDE, SIDE), dtype=np.float32)
    for c in range(3):
        out[0, c] = ((levels - MEAN[c]) / STD[c]).astype(np.float32)[pixels[:, :, c]]
    return out


def mask(raw, size, sigmoid):
    """The model's output as a mask of the photo's size, as rembg makes it."""
    import numpy as np
    from PIL import Image

    pred = raw[:, 0, :, :].astype(np.float64)
    if sigmoid:
        pred = 1 / (1 + np.exp(-pred))
    low, high = pred.min(), pred.max()
    pred = np.squeeze((pred - low) / (high - low) if high > low else np.zeros_like(pred))
    return Image.fromarray((pred * 255).astype("uint8"), mode="L").resize(size, Image.Resampling.LANCZOS)


def blurred(photo, mask=None):
    """The background of the photo blurred without the object: a blur of the whole photo spread the object's colours
    around it as a glow. Each pixel is the average of the background near it only (the object weighs nothing)."""
    import numpy as np
    from PIL import Image, ImageFilter

    radius = max(photo.size) / 30
    if mask is None:
        return photo.filter(ImageFilter.GaussianBlur(radius))
    # Pillow blurs only 8-bit pictures: the background premultiplied by its weight, and the weight, blurred apart.
    weight = 1 - np.asarray(mask, dtype=np.float32) / 255
    rgb = (np.asarray(photo, dtype=np.float32) * weight[..., None]).round().astype("uint8")
    blur = ImageFilter.GaussianBlur(radius)
    top = np.asarray(Image.fromarray(rgb, mode="RGB").filter(blur), dtype=np.float32)
    w = np.asarray(Image.fromarray((weight * 255).round().astype("uint8"), mode="L").filter(blur), dtype=np.float32)
    out = top * 255 / np.maximum(w, 1)[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"), mode="RGB")


def session(key):
    import onnxruntime as ort

    ort.set_default_logger_severity(3)
    # Without the memory arena the peak is half (RMBG 2.0 6.7 GiB instead of 12.8, BiRefNet lite 5.9 instead of
    # 11.6, three photos on a Core i7), each photo a third slower: memory counts more on a budget PC.
    options = ort.SessionOptions()
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    return ort.InferenceSession(str(path(key)), options, providers=["CPUExecutionProvider"])


def remove(files, key, report, run=None, folder=None, background=None):
    """Writes each photo without its background into folder (made when missing), beside it without one; returns the
    new files. background: a new one (see backdrop), the photo then a JPEG on it. A photo with a transparent background
    already takes its transparency as the mask, without the model; the model is loaded only for the others. run: the
    model, for tests."""
    from PIL import Image, ImageOps

    out = []
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
    for i, photo in enumerate(files, 1):
        report(tr("Фото {i}/{n} · {name}", i=i, n=len(files), name=photo.name))
        with Image.open(photo) as opened:
            img = ImageOps.exif_transpose(opened).convert("RGBA")
        if cut(photo):
            m = img.getchannel("A")
        else:
            run = run or session(key)
            m = mask(run.run(None, {run.get_inputs()[0].name: tensor(img)})[0], img.size, MODELS[key]["sigmoid"])
        if background:
            result = Image.composite(img.convert("RGB"), backdrop(img, img.size, background, m), m)
            dest = target(photo, folder, NEW, ".jpg")
            result.save(dest, quality=95)
        else:
            result = Image.composite(img, Image.new("RGBA", img.size, 0), m)
            dest = target(photo, folder)
            result.save(dest)
        out.append(dest)
    return out
