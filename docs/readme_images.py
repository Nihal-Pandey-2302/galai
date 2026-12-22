# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=10"]
# ///
"""The README's pictures (the judges' cards, How it works, a live day), drawn from docs/img/pictures.json.

    cd sim && uv run python ../docs/readme_numbers.py --write    # pictures.json, from the data files
    cd .. && uv run docs/readme_images.py                         # docs/img/*.png (needs google-chrome)

Every word and figure in a picture is read from pictures.json, which docs/readme_numbers.py writes from the same
dicts as the README's alt text; nothing is typed here but layout and colour. Colours are the web app's tokens,
read from web/src/index.css; the font is Noto Sans, from the web app's font package when it is installed.
Each PNG carries the SHA-256 of this script and of its part of pictures.json (text chunk "galai:src-sha256");
sim/tests/test_readme_images.py fails when either changed and the picture was not redrawn; the colours drawn are
stored too ("galai:tokens") and checked against web/src/index.css, so a new token value also asks for a redraw.
"""
import hashlib
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
from PIL.PngImagePlugin import PngInfo

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / 'docs' / 'img'
SRC = IMG / 'pictures.json'
HASH_KEY = 'galai:src-sha256'
WIDTH = {'desktop': 1000, 'phone': 420}          # CSS px; drawn at 2x

# the web app's tokens; the fallback is used only for a token index.css does not define yet
FALLBACK = {'bg': '#f6f5f2', 'surface': '#fcfcfb', 'surface-2': '#efeee9', 'line': '#dcdad3', 'ink': '#17181a',
            'ink-2': '#52514e', 'ink-3': '#6b6a65', 'galai': '#c2410c', 'base': '#2569a8', 'base-soft': '#d6e4f1',
            'cheap': '#d9ecd6', 'dear': '#efe2da'}


def tokens() -> dict:
    css = (ROOT / 'web' / 'src' / 'index.css').read_text()
    root = css[css.index(':root'):]
    root = root[:root.index('}')]
    found = dict(re.findall(r'--([a-z0-9-]+):\s*(#[0-9a-fA-F]{3,8})\s*;', root))
    return {k: found.get(k, v) for k, v in FALLBACK.items()}


def font_faces() -> str:
    """@font-face rules for the web app's self-hosted Noto Sans, if installed; else the system's Noto Sans."""
    pkg = ROOT / 'web' / 'node_modules' / '@fontsource' / 'noto-sans' / 'files'
    out = []
    for w in (400, 600, 700, 800):
        f = pkg / f'noto-sans-latin-{w}-normal.woff2'
        if f.exists():
            out.append(f"@font-face{{font-family:'Galai Sans';font-weight:{w};src:url('{f.as_uri()}') format('woff2')}}")
    return '\n'.join(out)


E = html.escape
MUTED = '#a3a19a'                                # the highest-load line: lighter than the billed line


def css(t: dict) -> str:
    return f"""
{font_faces()}
*{{box-sizing:border-box;margin:0}}
html,body{{background:transparent}}
body{{font-family:'Galai Sans','Noto Sans',sans-serif;color:{t['ink']};-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums}}
.frame{{background:{t['bg']};padding:28px;border-radius:20px}}
.grid{{display:grid;gap:16px}}
.card{{background:#fff;border:1px solid {t['line']};border-radius:12px;padding:24px;height:100%}}
.pts{{display:inline-block;background:{t['surface-2']};color:{t['ink']};border-radius:999px;padding:3px 11px;
  font-size:13px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;margin-bottom:10px}}
.k{{font-size:14px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:{t['ink-3']}}}
.big{{font-size:52px;font-weight:700;letter-spacing:-.01em;line-height:1.05;margin-top:10px;color:{t['ink']}}}
.big.galai{{color:{t['galai']}}}
.unit{{font-size:20px;font-weight:700;margin-top:4px;line-height:1.25}}
.s{{font-size:17px;color:{t['ink-2']};line-height:1.4;margin-top:10px}}
.band{{background:#fff;border:1px solid {t['line']};border-radius:12px;padding:18px 20px;display:grid;
  grid-template-columns:170px 1fr;gap:16px;align-items:center}}
.n{{width:38px;height:38px;border-radius:50%;background:{t['ink']};color:#fff;font-weight:700;font-size:20px;
  display:flex;align-items:center;justify-content:center;margin-bottom:8px}}
.bt{{font-size:24px;font-weight:700;line-height:1.15}}
.bs{{font-size:16px;color:{t['ink-2']};margin-top:4px;line-height:1.35}}
.row{{display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
.box{{border:1.5px solid #c9c6bc;border-radius:12px;padding:9px 13px;font-size:19px;font-weight:700;
  background:{t['surface']};line-height:1.2}}
.box small{{display:block;font-size:15px;font-weight:400;color:{t['ink-2']};margin-top:2px}}
.box.galai{{border:2.5px solid {t['galai']}}}
.box.ink{{border:2.5px solid {t['ink']}}}
.box.schneider{{border-color:{t['base']};background:{t['base-soft']}55}}
.ar{{width:26px;height:16px;flex:none}}
.eco{{background:#173b2c;color:#f3f1ea;border-radius:12px;padding:16px 20px;font-size:17px;line-height:1.45}}
.eco b{{color:#fff}}
.phone .band{{grid-template-columns:1fr;gap:12px}}
.phone .row{{flex-direction:column;align-items:stretch}}
.phone .ar{{transform:rotate(90deg);align-self:center}}
"""


def arrow(t: dict) -> str:
    return (f'<svg class="ar" viewBox="0 0 26 16"><path d="M1 8 H22 M15 2 L23 8 L15 14" fill="none" '
            f'stroke="{t["ink-3"]}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def judges(p: dict, t: dict, phone: bool) -> str:
    def card(c, size):
        return (f'<div class="card"><span class="pts">{c["points"]} points</span><p class="k">{E(c["name"])}</p>'
                f'<p class="big{" galai" if c["galai"] else ""}" style="font-size:{size}px">{E(c["figure"])}</p>'
                f'<p class="unit">{E(c["unit"])}</p><p class="s">{E(c["sentence"])}</p></div>')
    cs = p['cards']
    if phone:
        return '<div class="grid">' + ''.join(card(c, 48) for c in cs) + '</div>'
    return ('<div class="grid">'
            f'<div class="grid" style="grid-template-columns:1fr 1fr">{"".join(card(c, 52) for c in cs[:2])}</div>'
            f'<div class="grid" style="grid-template-columns:1fr 1fr 1fr">{"".join(card(c, 46) for c in cs[2:])}</div>'
            '</div>')


def how(p: dict, t: dict, phone: bool) -> str:
    out = []
    for i, st in enumerate(p['steps'], 1):
        boxes = arrow(t).join(f'<div class="box {b["style"]}">{E(b["name"])}<small>{E(b["detail"])}</small></div>'
                              for b in st['boxes'])
        note = f'<p class="bs" style="margin-top:8px">{E(st["note"])}</p>' if st['note'] else ''
        out.append(f'<div class="band"><div><div class="n">{i}</div><p class="bt">{E(st["title"])}</p>'
                   f'<p class="bs">{E(st["line"])}</p></div><div><div class="row">{boxes}</div>{note}</div></div>')
    if p['eco']:
        out.append(f'<div class="eco"><b>{E(p["eco"][0])}</b> {E(p["eco"][1])}</div>')
    return f'<div class="grid{" phone" if phone else ""}" style="gap:14px">' + ''.join(out) + '</div>'


def tmin(c: str) -> int:
    h, m = map(int, c.split(':'))
    return h * 60 + m if h >= 6 else (h + 24) * 60 + m          # the day runs 06:00 to 06:00


def chart(p: dict, t: dict, W: int, H: int) -> str:
    day, lg = p['day'], p['legend']
    al, fl = day['alert'], day['trip']
    pts = [(c, v) for c, v in day['kva'] if tmin(c) <= 24 * 60]       # 06:00 to midnight
    small = W < 600
    LS = 13 if small else 15
    items = ([('band', b, lg['bands'][b['kind']]) for b in day['bands']] +
             [('line', (t['ink'], '8 5', 2.5), lg['floor']), ('line', (MUTED, '2 4', 1.5), lg['md']),
              ('line', (t['ink'], '', 4), lg['start'])])
    per_row = 1 if small else 2
    rows = [items[i:i + per_row] for i in range(0, len(items), per_row)]
    x0, x1 = 60, W - 20
    y0 = 40 + len(rows) * (LS + 10) + 14
    y1 = H - 40
    X = lambda c: x0 + (tmin(c) - 360) / (24 * 60 - 360) * (x1 - x0)
    top = max(1800, max(v for _, v in pts), al['start_now_kva'])
    top = -(-top // 600) * 600
    Y = lambda v: y1 - v / top * (y1 - y0)
    fill = {'cheap': t['cheap'], 'dear': 'url(#dear)'}
    g = [f'<defs><pattern id="dear" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
         f'<rect width="8" height="8" fill="{t["dear"]}"/><line x1="0" y1="0" x2="0" y2="8" stroke="#fff" '
         f'stroke-width="2" opacity=".6"/></pattern></defs>',
         f'<rect width="{W}" height="{H}" fill="#fff" rx="12"/>',
         f'<text x="{x0 - 40}" y="26" font-size="{LS}" font-weight="700" fill="{t["ink"]}">{E(lg["title"])}</text>']
    for r, row in enumerate(rows):
        yy, xx = 26 + (r + 1) * (LS + 10), x0 - 40
        for kind, spec, label in row:
            if kind == 'band':
                g.append(f'<rect x="{xx}" y="{yy - LS + 1}" width="26" height="{LS}" rx="3" fill="{fill[spec["kind"]]}"/>')
            else:
                col, dash, sw = spec
                g.append(f'<line x1="{xx}" x2="{xx + 26}" y1="{yy - LS / 3:.1f}" y2="{yy - LS / 3:.1f}" stroke="{col}" '
                         f'stroke-width="{sw}" stroke-dasharray="{dash}"/>')
            g.append(f'<text x="{xx + 34}" y="{yy}" font-size="{LS}" fill="{t["ink-2"]}">{E(label)}</text>')
            xx += (x1 - x0 + 40) // per_row
    for b in day['bands']:
        a, z = max(b['start_h'], 6), min(b['end_h'], 24)
        if a < z:
            g.append(f'<rect x="{X(f"{a:02d}:00"):.1f}" y="{y0}" width="{X(f"{z % 24:02d}:00" if z < 24 else "00:00") - X(f"{a:02d}:00"):.1f}" '
                     f'height="{y1 - y0}" fill="{fill[b["kind"]]}" opacity=".75"/>')
    for v in range(0, top + 1, 600):
        g.append(f'<line x1="{x0}" x2="{x1}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#e6e4dd"/>'
                 f'<text x="{x0 - 8}" y="{Y(v) + 5:.1f}" font-size="{LS - 1}" text-anchor="end" fill="{t["ink-3"]}">{v:,}</text>')
    ticks = ('06:00', '12:00', '18:00', '00:00') if small else ('06:00', '09:00', '12:00', '15:00', '18:00', '21:00', '00:00')
    for c in ticks:
        g.append(f'<text x="{X(c):.1f}" y="{H - 14}" font-size="{LS - 1}" text-anchor="middle" fill="{t["ink-3"]}">{c}</text>')
    path = 'M' + ' L'.join(f'{X(c):.1f},{Y(v):.1f} {X(pts[i + 1][0]) if i + 1 < len(pts) else X(c):.1f},{Y(v):.1f}'
                           for i, (c, v) in enumerate(pts))
    g.append(f'<path d="{path}" fill="none" stroke="#173b2c" stroke-width="2.5"/>')
    g.append(f'<line x1="{x0}" x2="{x1}" y1="{Y(al["floor_kva"]):.1f}" y2="{Y(al["floor_kva"]):.1f}" stroke="{t["ink"]}" stroke-dasharray="8 5" stroke-width="2.5"/>'
             f'<line x1="{x0}" x2="{x1}" y1="{Y(al["md_so_far_kva"]):.1f}" y2="{Y(al["md_so_far_kva"]):.1f}" stroke="{MUTED}" stroke-dasharray="2 4" stroke-width="1.5"/>'
             f'<line x1="{X(al["now"]) - 16:.1f}" x2="{X(al["now"]) + 16:.1f}" y1="{Y(al["start_now_kva"]):.1f}" y2="{Y(al["start_now_kva"]):.1f}" stroke="{t["ink"]}" stroke-width="4"/>')
    for c, col, anc, dx in ((al['now'], t['ink'], 'end', -8), (fl['clock'], t['ink-2'], 'start', 8)):
        g.append(f'<line x1="{X(c):.1f}" x2="{X(c):.1f}" y1="{y0}" y2="{y1}" stroke="{col}" stroke-width="1.5" stroke-dasharray="3 4"/>'
                 f'<text x="{X(c) + dx:.1f}" y="{y0 + LS + 2}" font-size="{LS - 1}" font-weight="700" text-anchor="{anc}" fill="{col}" '
                 f'stroke="#fff" stroke-width="5" paint-order="stroke" stroke-linejoin="round">{c}</text>')
    return f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Galai Sans, Noto Sans, sans-serif">{"".join(g)}</svg>'


def live(p: dict, t: dict, phone: bool) -> str:
    ev = ''.join(f'<div class="card"><p class="k" style="color:{t["ink"]}">{E(e["clock"])}</p><p class="unit">{E(e["title"])}</p>'
                 f'<p class="s">{E(e["text"])}</p></div>' for e in p['events'])
    if phone:
        return f'<div class="grid">{chart(p, t, 364, 400)}{ev}</div>'
    return f'<div class="grid">{chart(p, t, 944, 400)}<div class="grid" style="grid-template-columns:1fr 1fr">{ev}</div></div>'


DRAW = {'judges': judges, 'how': how, 'live': live, 'pipeline': how}


def digest(part: dict) -> str:
    """SHA-256 of this script and of the picture's part of pictures.json (canonical JSON)."""
    h = hashlib.sha256(Path(__file__).read_bytes())
    h.update(json.dumps(part, sort_keys=True, ensure_ascii=False).encode())
    return h.hexdigest()


def shoot(page: str, width: int, out: Path, tmp: Path, meta: PngInfo) -> None:
    f = tmp / 'page.html'
    f.write_text(page)
    shot = tmp / 'shot.png'
    subprocess.run(['google-chrome', '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--window-size={width},4000',
                    '--force-device-scale-factor=2', '--default-background-color=00000000', f'--screenshot={shot}', f.as_uri()],
                   check=True, capture_output=True)
    im = Image.open(shot).convert('RGBA')
    box = im.getchannel('A').getbbox()             # the frame; the page around it is transparent
    if not box or box[3] >= im.size[1] - 2:
        sys.exit(f'{out.name}: nothing drawn, or the picture is taller than the 4000 px window')
    im = im.crop((0, 0, im.size[0], box[3]))
    im.save(out, pnginfo=meta, optimize=True)


def main() -> None:
    pics = json.loads(SRC.read_text())
    t = tokens()
    with tempfile.TemporaryDirectory() as tmp:
        for name, draw in DRAW.items():
            meta = PngInfo()
            meta.add_text(HASH_KEY, digest(pics[name]))
            meta.add_text('galai:tokens', json.dumps(t, sort_keys=True))   # the colours drawn; the test compares them to index.css
            for variant, width in WIDTH.items():
                body = draw(pics[name], t, variant == 'phone')
                page = (f'<!doctype html><meta charset="utf-8"><style>{css(t)}</style>'
                        f'<div class="frame" style="width:{width}px">{body}</div>')
                out = IMG / (f'{name}.png' if variant == 'desktop' else f'{name}.phone.png')
                shoot(page, width, out, Path(tmp), meta)
                print('wrote', out.relative_to(ROOT))


if __name__ == '__main__':
    main()
