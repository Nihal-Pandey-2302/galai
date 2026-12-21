"""Make the simulated phone photos of MSEDCL's public Dec 2025 sample bill (bill reader input "photo-2025-12").

These are NOT camera photos. Each page of the public PDF (../msedcl_ht-ia_2025-12.pdf, pages 1 to 3) is
rendered with pdftoppm, the consumer number and name are painted over, and a fixed-seed "phone photo"
treatment is applied: a slight perspective tilt, a small rotation, a soft lighting gradient with one
shadow edge, mild blur, sensor noise, JPEG at quality 80. Same inputs give the same bytes.

    cd sim && uv run --extra sie python tests/fixtures/bills/photo/make_photos.py

Writes 2025-12/p1.jpg, p2.jpg, p3.jpg next to this file. Needs poppler-utils, Pillow and numpy.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
PDF = HERE.parent / "msedcl_ht-ia_2025-12.pdf"
OUT = HERE / "2025-12"
DPI = 170
SEED = 20251231
PAGES = (1, 2, 3)
BLANK_W_PT = {1: 120, 2: 62, 3: 62}   # width of the painted box after "Consumer No.:" (the value field only)


def _words(page: int) -> list[tuple[float, float, float, float, str]]:
    html = subprocess.run(["pdftotext", "-bbox", "-f", str(page), "-l", str(page), str(PDF), "-"],
                          check=True, capture_output=True, text=True).stdout
    return [(float(a), float(b), float(c), float(d), w) for a, b, c, d, w in re.findall(
        r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', html)]


def blank_boxes(page: int) -> list[tuple[float, float, float, float]]:
    """Boxes (pt) over the consumer number and name: the field after each 'Consumer No.' label, and on
    page 1 the 'Consumer Name' field on the line below it (its label is not in the scan's text layer)."""
    ws, out = _words(page), []
    for i, (x0, y0, x1, y1, w) in enumerate(ws[:-1]):
        nxt = ws[i + 1]
        if w == "Consumer" and nxt[4].startswith("No"):
            end = nxt[2] + (ws[i + 2][2] - nxt[2] if i + 2 < len(ws) and ws[i + 2][4] == ":" else 0)
            h = y1 - y0
            out.append((end + 2, y0 - 0.4 * h, end + 2 + BLANK_W_PT[page], y1 + 0.4 * h))
            if page == 1:
                step = 2.3 * h                    # the next printed line
                out.append((end + 2, y0 - 0.4 * h + step, end + 2 + BLANK_W_PT[page], y1 + 0.4 * h + step))
    return out


def render(page: int) -> Image.Image:
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-r", str(DPI), "-png", "-f", str(page), "-l", str(page), str(PDF),
                        str(Path(d) / "p")], check=True, capture_output=True)
        return Image.open(next(Path(d).glob("p-*.png"))).convert("RGB")


def phone(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    w, h = img.size
    # the sheet on a darker desk, then a perspective tilt (top edge narrower, as if shot from below)
    pad = int(0.05 * w)
    desk = Image.new("RGB", (w + 2 * pad, h + 2 * pad), (92, 84, 74))
    desk.paste(img, (pad, pad))
    W, H = desk.size
    k = 0.025 * W
    # source corners in PIL's QUAD order: upper left, lower left, lower right, upper right
    src = [(k, 0), (0, H - k * 0.2), (W, H), (W - k * 0.6, k * 0.3)]
    desk = desk.transform((W, H), Image.Transform.QUAD, [c for p in src for c in p], Image.Resampling.BICUBIC,
                          fillcolor=(92, 84, 74))
    desk = desk.rotate(-1.3, resample=Image.Resampling.BICUBIC, fillcolor=(92, 84, 74))
    a = np.asarray(desk).astype(np.float32)
    # lighting: brighter top left, darker bottom right, and one soft shadow edge (a hand or the phone)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    light = 1.02 - 0.22 * (0.55 * xx / W + 0.45 * yy / H)
    edge = 0.62 * W + 0.12 * (yy - H / 2)
    shadow = 1 - 0.25 / (1 + np.exp(-(xx - edge) / (0.015 * W)))
    a *= (light * shadow)[..., None]
    a[..., 2] *= 0.96                                       # warm indoor light
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.9))
    a = np.asarray(out).astype(np.float32) + rng.normal(0, 3.5, (H, W, 1)) + rng.normal(0, 1.5, (H, W, 3))
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    for page in PAGES:
        img = render(page)
        draw = ImageDraw.Draw(img)
        s = DPI / 72
        boxes = blank_boxes(page)
        if not boxes:
            raise SystemExit(f"page {page}: 'Consumer No.' not found in the text layer; nothing blanked")
        for x0, y0, x1, y1 in boxes:
            draw.rectangle([x0 * s, y0 * s, x1 * s, y1 * s], fill=(40, 40, 40))
        phone(img, rng).save(OUT / f"p{page}.jpg", "JPEG", quality=80, optimize=False, progressive=False)
        print(f"wrote {OUT / f'p{page}.jpg'} ({len(boxes)} field(s) blanked)")


if __name__ == "__main__":
    main()
