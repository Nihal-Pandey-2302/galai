"""The README's pictures stay in step with the data, and their alt text says what they show.

docs/readme_numbers.py writes docs/img/pictures.json (every word and figure the pictures draw, and their alt text)
and the README's <picture> blocks; its --check keeps both in step with the data files. docs/readme_images.py draws
docs/img/*.png from pictures.json and writes into each PNG the SHA-256 of itself and of the picture's part of
pictures.json ("galai:src-sha256"). Read with the standard library, so the test needs no imaging package.
"""

import hashlib
import html
import json
import re
from pathlib import Path

import pytest

from test_architecture import png_text

ROOT = Path(__file__).resolve().parents[2]
IMG = ROOT / "docs" / "img"
PICS = json.loads((IMG / "pictures.json").read_text())
NAMES = ["judges", "how", "live", "pipeline"]
WHERE = {"judges": ("README.md", "docs/img"), "how": ("README.md", "docs/img"), "live": ("README.md", "docs/img"),
         "pipeline": ("docs/METHODOLOGY.md", "img")}


def digest(part: dict) -> str:
    h = hashlib.sha256((ROOT / "docs" / "readme_images.py").read_bytes())
    h.update(json.dumps(part, sort_keys=True, ensure_ascii=False).encode())
    return h.hexdigest()


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("variant", ["", ".phone"])
def test_png_is_drawn_from_the_current_pictures_json(name, variant):
    got = png_text(IMG / f"{name}{variant}.png").get("galai:src-sha256")
    assert got == digest(PICS[name]), (
        f"docs/img/{name}{variant}.png is stale: run `uv run docs/readme_images.py` from the repo root")


@pytest.mark.parametrize("name", NAMES)
def test_each_picture_is_shown_with_its_alt_text(name):
    doc, img = WHERE[name]
    readme = (ROOT / doc).read_text()
    alt = PICS[name]["alt"].replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    assert f'<source media="(max-width: 700px)" srcset="{img}/{name}.phone.png">' in readme
    assert f'<img alt="{alt}" src="{img}/{name}.png" width="100%">' in readme


def css_tokens() -> dict[str, str]:
    css = (ROOT / "web" / "src" / "index.css").read_text()
    root = css[css.index(":root"):]
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{3,8})\s*;", root[:root.index("}")]))


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("variant", ["", ".phone"])
def test_png_is_drawn_in_the_current_colour_tokens(name, variant):
    drawn = json.loads(png_text(IMG / f"{name}{variant}.png")["galai:tokens"])
    now = css_tokens()
    changed = {k: (v, now[k]) for k, v in drawn.items() if k in now and now[k].lower() != v.lower()}
    assert not changed, f"web/src/index.css tokens changed {changed}: run `uv run docs/readme_images.py`"


def test_alt_text_carries_every_drawn_figure():
    judges = PICS["judges"]["alt"]
    assert "points" not in judges and all("points" not in c for c in PICS["judges"]["cards"])   # no weights shown
    for c in PICS["judges"]["cards"]:
        for part in (c["name"], c["figure"], c["unit"], c["sentence"]):
            assert part in judges, part
    for name in ("how", "pipeline"):
        alt = PICS[name]["alt"]
        for st in PICS[name]["steps"]:
            for part in (st["title"], st["line"], st["note"], *(b["name"] for b in st["boxes"]), *(b["detail"] for b in st["boxes"])):
                assert part in alt, part
        for part in PICS[name]["eco"]:
            assert part in alt, part
    live = PICS["live"]["alt"]
    lg = PICS["live"]["legend"]
    for part in (lg["title"], lg["floor"], lg["md"], lg["start"], *lg["bands"].values(),
                 *(e[k] for e in PICS["live"]["events"] for k in ("clock", "title", "text"))):
        assert part in live, part
    assert html.unescape(html.escape(live)) == live
