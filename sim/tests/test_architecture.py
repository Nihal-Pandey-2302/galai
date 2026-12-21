"""docs/architecture.png and docs/ARCHITECTURE.md stay in step with docs/architecture.mmd.

The image is drawn by docs/arch_layers.py, which writes the SHA-256 of the .mmd it read into the PNG's
"galai:mmd-sha256" text chunk. Read with the standard library, so the test needs no imaging package.
"""

import hashlib
import struct
import zlib
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / "docs"


def png_text(path: Path) -> dict[str, str]:
    """The tEXt and zTXt chunks of a PNG."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"{path} is not a PNG"
    out, i = {}, 8
    while i < len(data):
        n, kind = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + n]
        if kind == b"tEXt":
            k, v = body.split(b"\0", 1)
            out[k.decode("latin-1")] = v.decode("latin-1")
        elif kind == b"zTXt":
            k, rest = body.split(b"\0", 1)
            out[k.decode("latin-1")] = zlib.decompress(rest[1:]).decode("latin-1")
        i += 12 + n
    return out


def test_png_is_drawn_from_the_current_mmd():
    want = hashlib.sha256((DOCS / "architecture.mmd").read_bytes()).hexdigest()
    got = png_text(DOCS / "architecture.png").get("galai:mmd-sha256")
    assert got == want, "docs/architecture.mmd changed: redraw the image with `uv run docs/arch_layers.py`"


def test_architecture_md_carries_the_mmd_source():
    mmd = (DOCS / "architecture.mmd").read_text()
    body = "\n".join(ln for ln in mmd.splitlines() if not ln.startswith("%%")).strip()
    assert body in (DOCS / "ARCHITECTURE.md").read_text(), "copy docs/architecture.mmd (without %% lines) into ARCHITECTURE.md"
