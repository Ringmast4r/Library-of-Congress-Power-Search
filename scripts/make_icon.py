"""Derive every icon from one source: assets/nw-globe-1024.png (the Net // Works globe, the same file the
hub and the other house tools use).

    -> assets/app.ico, assets/app.png, assets/app-32.png, public/img/favicon.png, public/img/nw-globe.png
       = the app: EXE file icon, window / taskbar / alt-tab icon, page favicon and the rail's still fallback.

    -> assets/globe-tile.ico (16, 20, 24, 32, 40, 48, 64, 96, 256), assets/globe-tile-256.png,
       docs/icon-strip.png (every frame on black and on white, to look at before shipping)
       = the Desktop\\TOOL BOX shortcut, the Start Menu shortcut and the tray icon: the same globe on a white
       rounded tile with a grey edge. The globe is dark ink on a clear ground, so without the tile it would
       vanish on the owner's black desktop and dark taskbar (DESKTOP-APP-MEMORANDUM, Rule 3).

The owner picked the globe for the shortcut on 2026-11-28 ("I liked the globe icons we had"), over Thoth.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
IMG = ROOT / "public" / "img"
GLOBE = ASSETS / "nw-globe-1024.png"
GLOBE_SIZES = [16, 24, 32, 48, 64, 128, 256]
SHORTCUT_SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 256]


def _square(im: Image.Image) -> Image.Image:
    bbox = im.getbbox()  # trim the transparent margin so the mark fills its box
    if bbox:
        im = im.crop(bbox)
    w, h = im.size
    side = max(w, h)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.alpha_composite(im, ((side - w) // 2, (side - h) // 2))
    return canvas


def globe(size: int) -> Image.Image:
    return _square(Image.open(GLOBE).convert("RGBA")).resize((size, size), Image.LANCZOS)


def tile(size: int) -> Image.Image:
    """The globe on a white rounded tile with a grey edge, drawn at 1024 px and brought down with Lanczos;
    a light sharpen where the lines would blur."""
    big = 1024
    out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(out).rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.17),
                                          fill=(255, 255, 255, 255), outline=(150, 150, 150, 255), width=12)
    inner = globe(int(big * 0.84))
    out.alpha_composite(inner, ((big - inner.width) // 2, (big - inner.height) // 2))
    frame = out.resize((size, size), Image.LANCZOS)
    if size <= 32:
        frame = frame.filter(ImageFilter.UnsharpMask(radius=0.6, percent=90, threshold=2))
    return frame


def strip(frames: list[Image.Image]) -> Image.Image:
    """Every frame side by side, once on black (the owner's desktop) and once on white."""
    pad = 12
    width = sum(f.width for f in frames) + pad * (len(frames) + 1)
    height = max(f.height for f in frames) + 2 * pad
    out = Image.new("RGBA", (width, height * 2), (0, 0, 0, 255))
    out.paste((255, 255, 255, 255), (0, height, width, height * 2))
    for row in (0, 1):
        x = pad
        for f in frames:
            out.alpha_composite(f, (x, row * height + (height - f.height) // 2))
            x += f.width + pad
    return out


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    IMG.mkdir(parents=True, exist_ok=True)
    (ROOT / "docs").mkdir(exist_ok=True)

    frames = [globe(s) for s in GLOBE_SIZES]
    frames[-1].save(ASSETS / "app.ico", format="ICO", sizes=[(s, s) for s in GLOBE_SIZES], append_images=frames[:-1])
    globe(256).save(ASSETS / "app.png")
    globe(32).save(ASSETS / "app-32.png")
    globe(64).save(IMG / "favicon.png")
    globe(128).save(IMG / "nw-globe.png")

    shots = [tile(s) for s in SHORTCUT_SIZES]
    shots[-1].save(ASSETS / "globe-tile.ico", format="ICO", sizes=[(s, s) for s in SHORTCUT_SIZES], append_images=shots[:-1])
    tile(256).save(ASSETS / "globe-tile-256.png")
    strip(shots).save(ROOT / "docs" / "icon-strip.png")

    print("globe      ->", ASSETS / "app.ico", "+", IMG / "favicon.png")
    print("globe tile ->", ASSETS / "globe-tile.ico", SHORTCUT_SIZES)
    print("look at    ->", ROOT / "docs" / "icon-strip.png")


if __name__ == "__main__":
    main()
