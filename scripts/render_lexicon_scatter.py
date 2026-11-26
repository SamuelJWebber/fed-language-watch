#!/usr/bin/env python3
"""Render the retrospective lexicon scatter (net_hawk vs same-day DGS2
move) as a static SVG, from the preserved results/lexicon_analysis.json.

Purpose: the frozen 2026-12-09 prospective protocol
(docs/prospective-protocol-2026-12-09.md) requires "the new point placed
against the retrospective scatter"; AUDIT_REPAIR_STATUS.md notes the
scatter visualization was not yet updated for the new point group. This
generator makes the scatter reproducible in-repo and accepts an optional
--new-point JSON so the December point can be overlaid at run time
WITHOUT touching the retrospective groups (post-freeze accumulation is
plotted distinctly and labeled descriptive only).

Encoding:
  x = net_hawk (word-diff score), y = same-day DGS2 change (bp)
  color = decision (hold/hike/cut)
  filled = full-era rows (used in group stats);
  open   = decision-only era rows (2026-06-17+, PLOTTED but EXCLUDED
           from group stats per the artifact's own caveat)
  new point (optional) = diamond, black outline, labeled with its date

Jitter: integer net_hawk values overlap heavily, so points get a small
deterministic jitter derived from the row date (documented; not random;
purely visual). Stats annotations are copied verbatim from
lexicon_analysis.json groups - never recomputed here.

Run from repo root: python3 scripts/render_lexicon_scatter.py
  [--new-point new_point.json] [--out docs/figures/lexicon_scatter.svg]
"""
import argparse
import hashlib
import json
from pathlib import Path

W, H = 1140, 640
ML, MR, MT, MB = 90, 260, 60, 110  # MR hosts the legend, outside the data region
DECISION_COLOR = {"hold": "#1f77b4", "hike": "#d62728", "cut": "#2ca02c"}


def jitter(date_str, span=0.18):
    h = int(hashlib.sha256(date_str.encode()).hexdigest()[:8], 16)
    return ((h % 1000) / 1000 - 0.5) * 2 * span


def render(data, new_point=None):
    rows = data["rows"]
    xs = [r["net_hawk"] for r in rows]
    ys = [r["dgs2_change_bp"] for r in rows]
    if new_point:
        xs.append(new_point["net_hawk"])
        ys.append(new_point["dgs2_change_bp"])
    x0, x1 = min(xs) - 0.6, max(xs) + 0.6
    y0, y1 = min(ys) - 3, max(ys) + 3

    def X(v):
        return ML + (v - x0) / (x1 - x0) * (W - ML - MR)

    def Y(v):
        return MT + (1 - (v - y0) / (y1 - y0)) * (H - MT - MB)

    el = []
    el.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" '
              f'height="{H}" font-family="DejaVu Sans, sans-serif">')
    el.append(f'<rect width="{W}" height="{H}" fill="white"/>')
    el.append(f'<text x="{W/2}" y="30" text-anchor="middle" '
              f'font-size="17" font-weight="bold">FOMC statement '
              f'language vs same-day 2y Treasury move (retrospective)'
              f'</text>')
    el.append(f'<text x="{W/2}" y="50" text-anchor="middle" '
              f'font-size="12" fill="#444">net_hawk from word-level '
              f'diff vs prior statement; DGS2 same-day change, bp; '
              f'n={data["n_rows"]} pairs</text>')

    # axes + zero lines
    el.append(f'<line x1="{ML}" y1="{Y(0)}" x2="{W-MR}" y2="{Y(0)}" '
              f'stroke="#888" stroke-width="1"/>')
    el.append(f'<line x1="{X(0)}" y1="{MT}" x2="{X(0)}" y2="{H-MB}" '
              f'stroke="#888" stroke-width="1"/>')
    el.append(f'<rect x="{ML}" y="{MT}" width="{W-ML-MR}" '
              f'height="{H-MT-MB}" fill="none" stroke="#333"/>')
    for v in range(int(x0) + 1, int(x1)):
        el.append(f'<line x1="{X(v)}" y1="{H-MB}" x2="{X(v)}" '
                  f'y2="{H-MB+5}" stroke="#333"/>')
        el.append(f'<text x="{X(v)}" y="{H-MB+20}" text-anchor="middle" '
                  f'font-size="11">{v}</text>')
    ystep = 5
    v = int(y0) - int(y0) % ystep
    while v <= y1:
        if v != 0:
            el.append(f'<line x1="{ML-5}" y1="{Y(v)}" x2="{ML}" '
                      f'y2="{Y(v)}" stroke="#333"/>')
            el.append(f'<text x="{ML-9}" y="{Y(v)+4}" text-anchor="end" '
                      f'font-size="11">{v}</text>')
        v += ystep
    el.append(f'<text x="{W/2}" y="{H-60}" text-anchor="middle" '
              f'font-size="13">net_hawk (hawkish minus dovish word '
              f'changes)</text>')
    el.append(f'<text x="{ML}" y="{MT-12}" font-size="13">'
              f'same-day DGS2 change (bp)</text>')

    # points: full era filled; decision-only open + flagged
    for r in rows:
        jx, jy = jitter(r["date"]), jitter(r["date"] + "y", 1.6)
        cx, cy = X(r["net_hawk"] + jx), Y(r["dgs2_change_bp"] + jy)
        color = DECISION_COLOR[r["decision"]]
        if r["era"] == "decision_only":
            el.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" '
                      f'fill="none" stroke="{color}" stroke-width="2"/>')
        else:
            el.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.5" '
                      f'fill="{color}" fill-opacity="0.55"/>')

    # optional post-freeze point. A non-real demo point MUST carry
    # "synthetic": true in its JSON and is then labeled SYNTHETIC DEMO in
    # the render; demo output never ships as a real figure.
    if new_point:
        cx, cy = X(new_point["net_hawk"]), Y(new_point["dgs2_change_bp"])
        d = 9
        el.append(f'<polygon points="{cx},{cy-d} {cx+d},{cy} {cx},{cy+d} '
                  f'{cx-d},{cy}" fill="gold" stroke="black" '
                  f'stroke-width="2"/>')
        if new_point.get("synthetic"):
            label = (f'SYNTHETIC DEMO {new_point["date"]} - not an '
                     f'observation')
        else:
            label = (f'{new_point["date"]} (post-freeze; descriptive '
                     f'only, excluded from groups)')
        el.append(f'<text x="{cx+12}" y="{cy-8}" font-size="12" '
                  f'font-weight="bold">{label}</text>')

    # legend: in the right margin, outside the data region
    lx, ly = W - MR + 25, MT + 12
    el.append(f'<rect x="{lx-12}" y="{ly-16}" width="225" height="118" '
              f'fill="white" stroke="#999"/>')
    for i, dec in enumerate(("hike", "hold", "cut")):
        y = ly + i * 20
        el.append(f'<circle cx="{lx}" cy="{y}" r="5" '
                  f'fill="{DECISION_COLOR[dec]}" fill-opacity="0.7"/>')
        g = data["groups"][dec]
        el.append(f'<text x="{lx+12}" y="{y+4}" font-size="12">'
                  f'{dec}: n={g["n"]}, r={g["pearson"]}</text>')
    y = ly + 60
    el.append(f'<circle cx="{lx}" cy="{y}" r="5" fill="none" '
              f'stroke="#333" stroke-width="2"/>')
    el.append(f'<text x="{lx+12}" y="{y+4}" font-size="11">open = '
              f'decision-only era</text>')
    el.append(f'<text x="{lx+12}" y="{y+18}" font-size="10" fill="#666">'
              f'(excluded from group stats)</text>')

    # caveat footnote, verbatim from the artifact
    cav = data["caveats"]
    cav_text = cav[0] if isinstance(cav, list) else cav
    words = cav_text.split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) > 150:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    for i, ln in enumerate(lines[:3]):
        el.append(f'<text x="{ML}" y="{H-34+i*12}" font-size="10" '
                  f'fill="#666">{ln}</text>')
    el.append('</svg>')
    return "\n".join(el) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new-point", default=None,
                    help="JSON file: {date, decision, net_hawk, "
                         "dgs2_change_bp}; overlaid post-freeze, never "
                         "added to group stats")
    ap.add_argument("--out", default="docs/figures/lexicon_scatter.svg")
    args = ap.parse_args()
    data = json.loads(Path("results/lexicon_analysis.json").read_text())
    new_point = None
    if args.new_point:
        new_point = json.loads(Path(args.new_point).read_text())
        for k in ("date", "decision", "net_hawk", "dgs2_change_bp"):
            assert k in new_point, f"new point missing {k}"
    svg = render(data, new_point)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(svg)
    print("wrote", args.out, f"({len(svg)} bytes)")


if __name__ == "__main__":
    main()
