"""Derive every icon from two sources.

    assets/nw-globe-1024.png  (the Net // Works globe, the same file the hub and the other house tools use)
        -> assets/app.ico, assets/app.png, assets/app-32.png,
           public/img/favicon.png, public/img/nw-globe.png
        = the app: EXE file icon, window / taskbar / alt-tab icon, page favicon and the rail's still fallback.

    assets/thoth/thoth-master.jpg  (Thoth, the ibis-headed keeper of writing and of libraries, from the
                               house icon-demos set, thoth-2.jpg: gold and teal on a black rounded tile)
        -> assets/thoth.ico (16, 20, 24, 32, 40, 48, 64, 96, 256), assets/thoth-256.png,
           docs/icon-strip.png (every frame on black and on white, to look at before shipping)
        = the Desktop\\TOOL BOX shortcut, the Start Menu shortcut and the tray icon.

Globe on the app, artwork on the shortcuts and the tray: the same split as the other house tools.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
IMG = ROOT / "public" / "img"
GLOBE = ASSETS / "nw-globe-1024.png"
ART = ASSETS / "thoth" / "thoth-master.jpg"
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


def art(size: int) -> Image.Image:
    """One frame from the master. The JPEG's black tile has white corners: they are cut away with the
    tile's own rounded shape (corner radius 215 of 1024, measured), and a thin grey edge is drawn so
    the tile still shows on the owner's black desktop (DESKTOP-APP-MEMORANDUM, Rule 3)."""
    src = Image.open(ART).convert("RGBA")
    big = src.size[0]
    inset, radius = 6, 209
    mask = Image.new("L", src.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((inset, inset, big - 1 - inset, big - 1 - inset), radius=radius, fill=255)
    tile = Image.new("RGBA", src.size, (0, 0, 0, 0))
    tile.paste(src, (0, 0), mask)
    ImageDraw.Draw(tile).rounded_rectangle((inset, inset, big - 1 - inset, big - 1 - inset), radius=radius,
                                           outline=(92, 92, 92, 255), width=10)
    frame = tile.resize((size, size), Image.LANCZOS)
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

    shots = [art(s) for s in SHORTCUT_SIZES]
    shots[-1].save(ASSETS / "thoth.ico", format="ICO", sizes=[(s, s) for s in SHORTCUT_SIZES], append_images=shots[:-1])
    art(256).save(ASSETS / "thoth-256.png")
    strip(shots).save(ROOT / "docs" / "icon-strip.png")

    print("globe  ->", ASSETS / "app.ico", "+", IMG / "favicon.png")
    print("thoth  ->", ASSETS / "thoth.ico", SHORTCUT_SIZES)
    print("look at ->", ROOT / "docs" / "icon-strip.png")


if __name__ == "__main__":
    main()
