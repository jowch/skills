#!/usr/bin/env python3
"""Rasterize figures at their final print size and tile them into contact sheets.

A figure you have not looked at is not verified. Vector output (PDF, SVG) cannot
be inspected as text, and a PNG at screen scale hides overlapping labels and
hairline strokes. This renders every figure at the size it will be printed and
tiles them so one Read call covers several panels.

    figure_sheet.py OUT.png FIG [FIG ...] [--width-mm 183] [--per-sheet 4]

Writes OUT.png (and OUT_2.png, ... when there are more figures than fit) and
prints one manifest line per figure: path, sha256 prefix, source size, render dpi.
Record the sha256 in the inspection log so a later edit invalidates the record.
"""
import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

LABEL_H = 22
PAD = 10


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()[:12]


def render(path, width_mm, tmpdir):
    """Return (PIL image, dpi, note).

    Every figure comes back at the same print width, so one sheet is comparable
    throughout. `dpi` is the resolution the figure actually carries at that
    width: 300 for re-rendered vector output, and the source's own resolution
    for a raster, which is the number that says whether it can be printed.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"):
        img = Image.open(path).convert("RGB")
        dpi = img.width / (width_mm / 25.4)
        # Scale to the same print width as the vector figures, so one sheet is
        # comparable throughout. A raster below 300 dpi is upscaled, and looks
        # exactly as soft as it will look on the page.
        px = max(200, int(round(width_mm / 25.4 * 300)))
        if img.width != px:
            img = img.resize((px, max(1, round(img.height * px / img.width))),
                             Image.LANCZOS)
        return img, dpi, f"raster, {dpi:.0f}dpi at {width_mm:.0f}mm"
    if suffix == ".pdf":
        if not shutil.which("pdftoppm"):
            raise RuntimeError("pdftoppm not installed; install poppler-utils")
        # pdftoppm -scale-to-x fixes the pixel width; 300 ppi at width_mm.
        px = max(200, int(round(width_mm / 25.4 * 300)))
        out = Path(tmpdir) / (path.stem + "_r")
        subprocess.run(
            ["pdftoppm", "-png", "-r", "300", "-scale-to-x", str(px), "-scale-to-y", "-1",
             "-f", "1", "-l", "1", str(path), str(out)],
            check=True, capture_output=True,
        )
        pages = sorted(Path(tmpdir).glob(path.stem + "_r*.png"))
        if not pages:
            raise RuntimeError(f"pdftoppm produced no page for {path}")
        return Image.open(pages[0]).convert("RGB"), 300.0, "page 1 only"
    if suffix == ".svg":
        if not shutil.which("convert"):
            raise RuntimeError("no SVG rasterizer; install librsvg or imagemagick")
        px = max(200, int(round(width_mm / 25.4 * 300)))
        out = Path(tmpdir) / (path.stem + ".png")
        subprocess.run(["convert", "-density", "300", "-resize", f"{px}x", str(path), str(out)],
                       check=True, capture_output=True)
        return Image.open(out).convert("RGB"), 300.0, "rasterized from SVG"
    raise RuntimeError(f"unsupported figure format: {path.suffix}")


def sheet(items, out_path):
    """Tile (label, image) pairs into one sheet, two columns."""
    cols = 1 if len(items) == 1 else 2
    rows = (len(items) + cols - 1) // cols
    cw = max(im.width for _, im in items)
    ch = max(im.height for _, im in items) + LABEL_H
    W = cols * cw + (cols + 1) * PAD
    H = rows * ch + (rows + 1) * PAD
    canvas = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(canvas)
    for i, (label, im) in enumerate(items):
        r, c = divmod(i, cols)
        x = PAD + c * (cw + PAD)
        y = PAD + r * (ch + PAD)
        draw.text((x, y + 5), label, fill="black")
        canvas.paste(im, (x, y + LABEL_H))
        draw.rectangle([x - 1, y + LABEL_H - 1, x + im.width, y + LABEL_H + im.height],
                       outline="#999999")
    canvas.save(out_path)
    return canvas.size


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="output contact sheet (.png)")
    ap.add_argument("figures", nargs="+")
    ap.add_argument("--width-mm", type=float, default=183.0,
                    help="final printed width of each figure in mm (default 183)")
    ap.add_argument("--per-sheet", type=int, default=4, help="figures per sheet (default 4)")
    a = ap.parse_args(argv)
    if a.per_sheet < 1:
        ap.error("--per-sheet must be at least 1")
    if a.width_mm <= 0:
        ap.error("--width-mm must be positive")

    out = Path(a.out)
    rendered, failures = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for f in a.figures:
            try:
                im, dpi, note = render(f, a.width_mm, tmp)
            except Exception as exc:  # a figure that will not render is itself a finding
                failures.append((f, str(exc)))
                continue
            print(f"{f}\tsha256:{sha256(f)}\t{im.width}x{im.height}px\t{dpi:.0f}dpi\t{note}")
            rendered.append((f"{Path(f).name}  sha256:{sha256(f)}", im))

        if not rendered:
            for f, err in failures:
                print(f"FAILED\t{f}\t{err}", file=sys.stderr)
            return 1

        sheets = []
        for i in range(0, len(rendered), max(1, a.per_sheet)):
            chunk = rendered[i:i + max(1, a.per_sheet)]
            p = out if i == 0 else out.with_name(f"{out.stem}_{i // a.per_sheet + 1}{out.suffix}")
            size = sheet(chunk, p)
            sheets.append((p, size))

    for p, size in sheets:
        print(f"sheet\t{p}\t{size[0]}x{size[1]}px")
    for f, err in failures:
        print(f"FAILED\t{f}\t{err}", file=sys.stderr)
    print(f"\nNow open each sheet and record one finding per panel. {len(sheets)} sheet(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
