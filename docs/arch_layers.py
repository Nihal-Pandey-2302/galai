# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=10"]
# ///
"""The architecture image, in the three layers of Schneider Electric's EcoStruxure, drawn from docs/architecture.mmd.

    uv run docs/arch_layers.py        # writes docs/architecture.png and docs/architecture.pdf (needs google-chrome)

Nodes, groups, edges and their labels are parsed from the .mmd; only the positions and routes below are set
here. A node without a position, an edge without a route, a box outside its layer, or any drawn text that is
not in the .mmd (its comments included) stops the build, so the picture cannot drift from the file. The PNG
carries the SHA-256 of the .mmd it was drawn from (text chunk "galai:mmd-sha256"); sim/tests/test_architecture.py
fails when the .mmd changes and the image was not redrawn.
"""
import hashlib
import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageFont
from PIL.PngImagePlugin import PngInfo

DOCS = Path(__file__).resolve().parent
MMD = DOCS / 'architecture.mmd'
PNG, PDF = DOCS / 'architecture.png', DOCS / 'architecture.pdf'
HASH_KEY = 'galai:mmd-sha256'

FONT = '/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf'
FONT_B = '/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf'
INK, INK2, INK3 = '#17181a', '#52514e', '#6b6a65'
GALAI, GALAI_SOFT, BASE, BASE_SOFT = '#c2410c', '#f6dccf', '#2569a8', '#d6e4f1'
SURF, SURF2 = '#fcfcfb', '#efeee9'

SIZE, LINE_H, PAD, SMALL = 20, 25, 10, 18
W, H = 1792, 1050
STYLE = {   # class -> (fill, stroke, dashed)
    'input': (SURF, INK3, False), 'model': (SURF, INK3, False), 'core': (GALAI_SOFT, GALAI, False),
    'api': (SURF2, INK2, False), 'web': (BASE_SOFT, BASE, False), 'sim': (SURF, INK3, True),
    'plant': ('#ffffff', INK2, False),
}
SHOW_SECOND = {'sim', 'plant'}      # these boxes keep their bracketed line: simulated, or started by hand
SHOW_TWO = {'SIER', 'LIVE'}         # and these keep their second line: optional and paid, or only for the public demo

D = 40                              # vertical offset of the apps layer's boxes below its title
POS = {   # x, y, width of each box; its height follows from its text
    'PDF': (16, 52 + D, 268), 'MAN': (16, 112 + D, 268), 'PHOTO': (16, 190 + D, 268), 'ONB': (16, 520 + D, 268),
    'BR': (350, 82 + D, 200), 'SIER': (350, 165 + D, 250), 'CAL': (350, 306 + D, 200), 'SHOP': (350, 520 + D, 200),
    'LIVE': (1332, 40 + D, 182),
    'BE': (730, 82 + D, 200), 'TL': (730, 190 + D, 200), 'PLAN': (730, 505 + D, 200),
    'VIEWS': (1120, 170 + D, 180), 'EVAL': (1120, 330 + D, 180), 'SIM': (1120, 505 + D, 180),
    'API': (1340, 317 + D, 170),
    'HOME': (1540, 226 + D, 200), 'AUD': (1540, 312 + D, 200), 'OWN': (1540, 373 + D, 200), 'SUP': (1540, 434 + D, 200),
    'SHARE': (1540, 520 + D, 200),
    'CSV': (350, 770, 200), 'GW': (580, 770, 240),
    'EM': (580, 902, 300), 'FURN': (1060, 902, 300),
}
BANDS = {   # layer -> (x0, y0, x1, y1, fill)
    'APPS': (326, 8, 1784, 684, '#fbf2ec'),
    'EDGE': (326, 702, 1784, 846, '#eef3f8'),
    'PRODUCTS': (326, 864, 1784, 1042, '#f1f1ec'),
}
SHORT_TITLE = {'WEB': ('Web', 'English, Hindi, Marathi')}
BAND_TITLE = {'EDGE': 'Edge control'}   # the full title would sit under the gateway's line
LEGEND = [   # pieces of the .mmd's comments, drawn under the inputs
    'Dashed boxes are simulated in the demo.',
    'Galai advises; the supervisor starts every heat.',
    'The layers as Schneider names them: connected products; edge control; apps, analytics and services.',
    'Galai is not an EcoStruxure product and connects to no EcoStruxure software; the layers say where each part sits.',
]


def fail(msg):
    sys.exit(msg)


def parse(text: str):
    """Nodes, groups (with their parent and member nodes) and edges of the .mmd."""
    nodes, groups, edges, stack = {}, {}, [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('%%') or line.startswith('classDef') or line.startswith('flowchart'):
            continue
        m = re.match(r'subgraph (\w+)\["(.*)"\]$', line)
        if m:
            groups[m[1]] = {'title': m[2], 'parent': stack[-1] if stack else None, 'nodes': []}
            stack.append(m[1])
            continue
        if line == 'end':
            stack.pop()
            continue
        m = re.match(r'(\w+)\["(.*)"\]:::(\w+)$', line)
        if m:
            nodes[m[1]] = {'label': m[2], 'cls': m[3], 'group': stack[-1] if stack else None}
            for g in stack:
                groups[g]['nodes'].append(m[1])
            continue
        m = re.match(r'(\w+)\s+(-->|-->\|"([^"]*)"\||-\.->|-\. "([^"]*)" \.->|-\. "([^"]*)" \.-)\s+(\w+)$', line)
        if m:
            op = m[2]
            edges.append({'a': m[1], 'b': m[6], 'label': m[3] or m[4] or m[5] or '',
                          'dotted': op.startswith('-.'), 'arrow': not op.endswith('.-')})
            continue
        fail(f'architecture.mmd line not understood: {line}')
    for e in edges:
        for k in (e['a'], e['b']):
            if k not in nodes:
                fail(f'architecture.mmd edge uses an undefined node {k}')
    return nodes, groups, edges


def wrap(text: str, width: int, size: int, bold=False) -> list[str]:
    f = ImageFont.truetype(FONT_B if bold else FONT, size)
    out, cur = [], ''
    for w in text.split(' '):
        t = f'{cur} {w}'.strip()
        if f.getlength(t) <= width or not cur:
            cur = t
        else:
            out.append(cur)
            cur = w
    return out + [cur]


def diagram() -> str:
    src = MMD.read_text()
    nodes, groups, edges = parse(src)
    if set(POS) != set(nodes):
        fail(f'positions and nodes differ: missing {sorted(set(nodes) - set(POS))}, extra {sorted(set(POS) - set(nodes))}')
    flat = src.replace('<br/>', ' ')
    drawn = []

    def text(x, y, s, size=SIZE, anchor='start', weight=400, fill=INK):
        drawn.append(s)
        return (f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" '
                f'fill="{fill}">{html.escape(s)}</text>')

    box, out_nodes = {}, []
    for k, n in nodes.items():
        x, y, w = POS[k]
        parts = n['label'].split('<br/>')
        shown = parts[:2] if k in SHOW_TWO else [parts[0]] + ([p for p in parts[1:] if p.startswith('(')][:1] if n['cls'] in SHOW_SECOND else [])
        lines = [ln for p in shown for ln in wrap(p, w - 2 * PAD, SIZE, bold=(p is parts[0]))]
        nb = len(wrap(parts[0], w - 2 * PAD, SIZE, bold=True))
        h = 2 * PAD + LINE_H * len(lines) - 4
        box[k] = (x, y, w, h)
        fill, stroke, dashed = STYLE[n['cls']]
        out_nodes.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" '
                         f'stroke-width="2"{" stroke-dasharray=\"7 5\"" if dashed else ""}/>')
        for i, ln in enumerate(lines):
            out_nodes.append(text(x + PAD, y + PAD + 18 + i * LINE_H, ln, SIZE, weight=700 if i < nb else 400,
                                  fill=INK if i < nb else INK2))

    out_groups = []
    for g, (x0, y0, x1, y1, fill) in BANDS.items():          # the three layers, full width
        if g not in groups:
            fail(f'architecture.mmd has no layer {g}')
        out_groups.append(f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="14" fill="{fill}" '
                          f'stroke="#cfcbc0" stroke-width="1.5"/>')
        out_groups.append(text(x0 + 14, y0 + 30, BAND_TITLE.get(g, groups[g]['title']), 23, weight=700, fill=INK))
        for k in groups[g]['nodes']:                           # every box sits inside its layer, clear of the edge
            x, y, w, h = box[k]
            if not (x0 < x and x + w < x1 and y0 + 36 < y and y + h < y1 - 6):
                fail(f'{k} does not fit inside the {g} layer: box {x},{y},{w},{h:.0f}, layer {x0},{y0},{x1},{y1}')
    for g in groups:                                           # the inner frames, from their members' boxes
        if g in BANDS:
            continue
        mem = [box[k] for k in groups[g]['nodes']]
        x0 = min(b[0] for b in mem) - 12; x1 = max(b[0] + b[2] for b in mem) + 12
        y1 = max(b[1] + b[3] for b in mem) + 12
        full = groups[g]['title'].replace('<br/>', ' ')
        tl = list(SHORT_TITLE[g]) if g in SHORT_TITLE else wrap(full, x1 - x0 - 20, SMALL, bold=True)
        if g in SHORT_TITLE and not all(t in full for t in tl):
            fail(f'short title for {g} is not in its architecture.mmd title')
        y0 = min(b[1] for b in mem) - 12 - 24 * len(tl)
        inner = groups[g]['parent'] is not None
        out_groups.append(f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" rx="12" '
                          f'fill="{"#ffffffaa" if inner else "none"}" stroke="{INK3 if inner else "#b9b7ae"}" stroke-width="1.5"/>')
        for i, ln in enumerate(tl):
            light = g in SHORT_TITLE and i > 0
            out_groups.append(text(x0 + 10, y0 + 22 + i * 24, ln, SMALL + 1, weight=400 if light else 700,
                                   fill=INK3 if light else INK2))

    def R(k, f=.5): x, y, w, h = box[k]; return (x + w, y + h * f)
    def L(k, f=.5): x, y, w, h = box[k]; return (x, y + h * f)
    def T(k, f=.5): x, y, w, h = box[k]; return (x + w * f, y)
    def B(k, f=.5): x, y, w, h = box[k]; return (x + w * f, y + h)

    def elbow(p, q, mx=None):
        mx = (p[0] + q[0]) / 2 if mx is None else mx
        return [p, (mx, p[1]), (mx, q[1]), q]

    lane = {'plan_api': 640, 'sup_sim': 656, 'sim_em': 855}
    gw_up = T('GW', .1)[0]
    route = {
        ('PDF', 'BR'): elbow(R('PDF'), L('BR', .3)),
        ('MAN', 'BR'): elbow(R('MAN'), L('BR', .75)),
        ('BR', 'CAL'): [R('BR', .85), (625, R('BR', .85)[1]), (625, R('CAL', .2)[1]), R('CAL', .2)],
        ('PHOTO', 'SIER'): [R('PHOTO'), (350, R('PHOTO')[1])],
        ('SIER', 'BR'): [T('SIER', .3), (T('SIER', .3)[0], B('BR')[1])],
        ('SUP', 'LIVE'): [R('SUP', .12), (1766, R('SUP', .12)[1]), (1766, R('LIVE', .5)[1]), R('LIVE', .5)],
        ('LIVE', 'PLAN'): [L('LIVE', .2), (990, L('LIVE', .2)[1]), (990, box['PLAN'][1] - 25), (T('PLAN', .85)[0], box['PLAN'][1] - 25), T('PLAN', .85)],
        ('BE', 'BR'): [L('BE'), R('BR')],
        ('TL', 'BE'): [T('TL'), B('BE')],
        ('ONB', 'SHOP'): [R('ONB'), L('SHOP')],
        ('CAL', 'SHOP'): [B('CAL', .15), T('SHOP', .15)],
        ('FURN', 'EM'): [L('FURN', .5), (R('EM')[0], L('FURN', .5)[1])],
        ('EM', 'GW'): [(B('GW')[0], T('EM')[1]), B('GW')],
        ('GW', 'CAL'): [T('GW', .1), (gw_up, R('CAL', .7)[1]), R('CAL', .7)],
        ('CSV', 'CAL'): [L('CSV'), (316, L('CSV')[1]), (316, L('CAL', .5)[1]), L('CAL', .5)],
        ('GW', 'API'): [R('GW'), (1425, R('GW')[1]), B('API', .5)],
        ('SHOP', 'PLAN'): [R('SHOP'), (730, R('SHOP')[1])],
        ('TL', 'PLAN'): [B('TL'), T('PLAN')],
        ('TL', 'EVAL'): elbow(R('TL', .3), L('EVAL', .25), 1060),
        ('PLAN', 'EVAL'): elbow(R('PLAN', .25), L('EVAL', .75), 1030),
        ('PLAN', 'SIM'): [R('PLAN', .6), (1120, R('PLAN', .6)[1])],
        ('SIM', 'EVAL'): [T('SIM', .8), B('EVAL', .8)],
        ('SIM', 'EM'): [B('SIM', .3), (B('SIM', .3)[0], lane['sim_em']), (T('EM', .85)[0], lane['sim_em']), T('EM', .85)],
        ('EVAL', 'VIEWS'): [T('EVAL'), B('VIEWS')],
        ('EVAL', 'API'): [R('EVAL'), (1340, R('EVAL')[1])],
        ('VIEWS', 'API'): elbow(R('VIEWS'), L('API', .2), 1314),
        ('PLAN', 'API'): [B('PLAN'), (B('PLAN')[0], lane['plan_api']), (1322, lane['plan_api']), (1322, L('API', .8)[1]), L('API', .8)],
        ('API', 'HOME'): elbow(R('API', .2), L('HOME'), 1519),
        ('API', 'AUD'): elbow(R('API', .4), L('AUD'), 1519),
        ('API', 'OWN'): elbow(R('API', .6), L('OWN'), 1519),
        ('API', 'SUP'): elbow(R('API', .8), L('SUP'), 1519),
        ('API', 'SHARE'): elbow(R('API', .95), L('SHARE'), 1519),
        ('SHARE', 'SUP'): [T('SHARE'), B('SUP')],
        ('SUP', 'SIM'): [R('SUP', .35), (1762, R('SUP', .35)[1]), (1762, lane['sup_sim']), (B('SIM', .65)[0], lane['sup_sim']), B('SIM', .65)],
        ('SUP', 'FURN'): [R('SUP', .7), (1774, R('SUP', .7)[1]), (1774, L('FURN', .5)[1] - 20), (R('FURN')[0], L('FURN', .5)[1] - 20)],
    }
    label_at = {   # (x, baseline y, anchor); y 0 = just above a straight edge
        ('BE', 'BR'): (640, 0, 'middle'),
        ('SIER', 'BR'): (T('SIER', .3)[0] + 8, (B('BR')[1] + box['SIER'][1]) / 2 + 7, 'start'),
        ('SUP', 'LIVE'): (1640, R('LIVE', .5)[1] - 8, 'middle'),
        ('LIVE', 'PLAN'): (1000, L('LIVE', .2)[1] + 30, 'start'),
        ('EM', 'GW'): (B('GW')[0] + 10, T('EM')[1] - 10, 'start'),
        ('FURN', 'EM'): ((R('EM')[0] + L('FURN')[0]) / 2, 0, 'middle'),
        ('PLAN', 'SIM'): (1025, box['PLAN'][1] + box['PLAN'][3] * .6 + 23, 'middle'),
        ('SIM', 'EVAL'): (box['SIM'][0] + box['SIM'][2] * .8 - 8, box['EVAL'][1] + box['EVAL'][3] + 40, 'end'),
        ('GW', 'API'): (1050, R('GW')[1] - 8, 'middle'),
        ('SIM', 'EM'): (980, BANDS['EDGE'][3] - 6, 'middle'),   # inside the edge layer, clear of its border
        ('SUP', 'SIM'): (1500, lane['sup_sim'] - 7, 'middle'),
        ('SUP', 'FURN'): (1540, L('FURN', .5)[1] - 28, 'middle'),
    }
    extra = set(route) - {(e['a'], e['b']) for e in edges}
    if extra:
        fail(f'routes for edges that are not in architecture.mmd: {sorted(extra)}')
    out_edges, out_labels = [], []
    f = ImageFont.truetype(FONT, SMALL)
    for e in edges:
        k = (e['a'], e['b'])
        if k not in route:
            fail(f'no route for the edge {k[0]} -> {k[1]}')
        pts = route[k]
        d = 'M' + ' L'.join(f'{x:.1f},{y:.1f}' for x, y in pts)
        out_edges.append(f'<path d="{d}" fill="none" stroke="{INK2}" stroke-width="2"'
                         f'{" stroke-dasharray=\"6 5\"" if e["dotted"] else ""}{" marker-end=\"url(#arr)\"" if e["arrow"] else ""}/>')
        if e['label']:
            if k not in label_at:
                fail(f'no place for the label of {k[0]} -> {k[1]}')
            x, y, anc = label_at[k]
            if y == 0:
                y = pts[0][1] - 8
            wl = f.getlength(e['label'])
            x0 = x - wl / 2 if anc == 'middle' else x - wl if anc == 'end' else x
            out_labels.append(f'<rect x="{x0 - 4:.0f}" y="{y - 17:.0f}" width="{wl + 8:.0f}" height="23" rx="3" fill="#ffffff" opacity=".9"/>')
            out_labels.append(text(x, y, e['label'], SMALL, anc, fill=INK2))

    legend, y = [], 700
    for s in LEGEND:
        for ln in wrap(s, 280, 17):
            legend.append(text(16, y, ln, 17, fill=INK2))
            y += 23
        y += 12
    for s in drawn:
        if s not in flat and s.rstrip(';') not in flat:
            fail(f'draws text not in architecture.mmd: {s!r}')
    marker = (f'<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" '
              f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK2}"/></marker></defs>')
    body = marker + ''.join(out_groups) + ''.join(out_edges) + ''.join(out_nodes) + ''.join(out_labels) + ''.join(legend)
    return (f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" font-family="Noto Sans, sans-serif" '
            f'aria-label="Galai architecture in three layers, drawn from docs/architecture.mmd">{body}</svg>')


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Galai: solution architecture</title>
<style>
{fonts}
  @page {{ size: 1920px 1290px; margin: 0; }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; width: 1920px; height: 1290px; background: #f6f5f2; font-family: "Noto Sans", sans-serif; color: #17181a; font-variant-numeric: tabular-nums; }}
  header {{ padding: 26px 64px 0; }}
  h1 {{ margin: 0; font-size: 34px; font-weight: 700; color: #17181a; }}
  header p {{ margin: 6px 0 0; font-size: 20px; color: #52514e; }}
  .d {{ padding: 14px 64px 0; }}
  .d svg {{ display: block; width: 1792px; height: auto; }}
  footer {{ margin: 12px 64px 0; font-size: 16px; color: #6b6a65; }}
</style></head><body>
<header><h1>Galai: solution architecture</h1>
<p>Drawn in the three layers of Schneider Electric's EcoStruxure architecture. Galai sits in the apps and analytics layer: it reads an EM6400NG-class meter through a Modbus gateway on the shop floor, and every number on screen comes from its evaluator or bill engine.</p></header>
<div class="d">
{svg}
</div>
<footer>Layers as named in Schneider Electric's EcoStruxure architecture overview (productinfo.schneider-electric.com; Internet Archive copy of 20 Apr 2026). The meter in the demo is simulated on Schneider's published EM6400NG register list; every unit in the demo is synthetic.</footer>
</body></html>
"""


def font_faces() -> str:
    """The web app's self-hosted Noto Sans (web/src/fonts.css), when web/node_modules is installed; else the system's."""
    pkg = DOCS.parent / 'web' / 'node_modules' / '@fontsource' / 'noto-sans' / 'files'
    return '\n'.join(f"@font-face {{{{ font-family: 'Noto Sans'; font-weight: {w}; src: url('{f.as_uri()}') format('woff2'); }}}}"
                     .replace('{{', '{').replace('}}', '}')
                     for w in (400, 600, 700, 800) if (f := pkg / f'noto-sans-latin-{w}-normal.woff2').exists())


def main():
    digest = hashlib.sha256(MMD.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'architecture.html'
        out.write_text(PAGE.format(svg=diagram(), fonts=font_faces()))
        shot = Path(tmp) / 'shot.png'
        subprocess.run(['google-chrome', '--headless=new', '--disable-gpu', '--hide-scrollbars', '--window-size=1920,1290',
                        '--force-device-scale-factor=2', f'--screenshot={shot}', out.as_uri()], check=True, capture_output=True)
        subprocess.run(['google-chrome', '--headless=new', '--disable-gpu', '--no-pdf-header-footer',
                        f'--print-to-pdf={PDF}', out.as_uri()], check=True, capture_output=True)
        meta = PngInfo()
        meta.add_text(HASH_KEY, digest)
        Image.open(shot).convert('RGB').save(PNG, pnginfo=meta, optimize=True)
    print('wrote', PNG, PDF, 'from architecture.mmd', digest[:12])


if __name__ == '__main__':
    main()
