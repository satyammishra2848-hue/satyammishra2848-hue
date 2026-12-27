"""Draws the cloth on my profile: every patch is a merged pull request.

Merged pull requests are sewn on, open ones are chalk outlines.
Usage: python cloth.py [prs.json]   (without a file, it asks the GitHub API)
"""
import json
import math
import os
import random
import re
import sys
import urllib.request
from collections import Counter

from shapely.affinity import rotate
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

USER = "satyammishra2848-hue"

THEMES = {
    "dark": dict(cloth="#1b2440", edge="#121a31", weave="#ffffff", weave_o=.035, ripple="#c9cfe0", ripple_o=.42,
                 under="#a9977a", thread="#f0e5cd", shine="#ffffff", shadow="#0a0f1f", shadow_o=.55,
                 chalk="#dfe5f2", chalk_o=.6, whip="#f0e5cd", red="#d2553d", hem="#8f9abb"),
    "light": dict(cloth="#ece3d0", edge="#ddd1b8", weave="#5b4a2c", weave_o=.06, ripple="#33447a", ripple_o=.42,
                  under="#16203f", thread="#33447a", shine="#8f9fd0", shadow="#8a7a5a", shadow_o=.4,
                  chalk="#33447a", chalk_o=.6, whip="#fbf6ea", red="#b8412b", hem="#8a7a5a"),
}

# Each project has its own dye: (base, print)
DYES = {
    "llaske/sugarizer": [("#d49a2f", "#7c4a14"), ("#c4872a", "#f1dba6")],
    "shopstr-eng/shopstr": [("#a63f2e", "#efc9a5"), ("#8c3227", "#e0a24b")],
    "p4lang/p4c": [("#5f7a58", "#dfe0b8"), ("#4c6650", "#d9b45c")],
    "UsefulSoftwareCo/executor": [("#8a4f72", "#f0d3ac"), ("#74405f", "#dcb26a")],
}
OTHER_DYES = [("#5d7fa3", "#e9e1cc"), ("#7a5a78", "#e8cfa8"), ("#8a6a4a", "#efe0c0"), ("#3f7a7a", "#e6dcb8")]

NAMES = {
    "llaske/sugarizer": "Sugarizer",
    "shopstr-eng/shopstr": "Shopstr",
    "p4lang/p4c": "P4",
    "UsefulSoftwareCo/executor": "Executor",
}


# ---------- lettering: single strokes, sewn in satin stitch ----------
def arc(cx, cy, rx, ry, a0, a1):
    n = max(6, int(abs(a1 - a0) / 6))
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def letter_s(rx, ry):
    return [arc(rx, -3 * ry, rx, ry, -32, -270) + arc(rx, -ry, rx, ry, -90, 148)[1:]]


# name -> (advance width, strokes); y is 0 on the baseline and -1 at the top of small letters
LETTERS = {
    "S": (.92, letter_s(.46, .375)),
    "s": (.70, letter_s(.35, .25)),
    "a": (.96, [arc(.48, -.5, .48, .5, -40, -320), [(.96, -1.02), (.96, 0)]]),
    "t": (.60, [[(.24, -1.42), (.24, -.34)] + arc(.56, -.34, .32, .34, 180, 80), [(-.06, -1), (.60, -1)]]),
    "y": (.88, [[(0, -1), (0, -.44)] + arc(.44, -.44, .44, .44, 180, 0),
                [(.88, -1), (.88, .08)] + arc(.44, .08, .44, .40, 0, 140)]),
    "m": (1.40, [[(0, -1.02), (0, 0)], arc(.35, -.62, .35, .38, 180, 360) + [(.70, 0)],
                 arc(1.05, -.62, .35, .38, 180, 360) + [(1.40, 0)]]),
    "M": (1.24, [[(0, 0), (0, -1.5), (.62, -.56), (1.24, -1.5), (1.24, 0)]]),
    "i": (0, [[(0, -1), (0, 0)], [(0, -1.47), (0, -1.25)]]),
    "r": (.50, [[(0, -1.02), (0, 0)], arc(.46, -.52, .46, .48, 180, 282)]),
    "h": (.82, [[(0, -1.5), (0, 0)], arc(.41, -.58, .41, .42, 180, 360) + [(.82, 0)]]),
}


def word(text, x, y, size, gap=.46):
    strokes = []
    for ch in text:
        width, parts = LETTERS[ch]
        strokes += [[(x + px * size, y + py * size) for px, py in part] for part in parts]
        x += (width + gap) * size
    return strokes


# ---------- helpers ----------
def d(points, close=False):
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points) + ("Z" if close else "")


def lines_of(geom):
    if geom.is_empty:
        return []
    if geom.geom_type in ("LineString", "LinearRing"):
        return [list(geom.coords)]
    return [line for g in getattr(geom, "geoms", []) for line in lines_of(g)]


def rings(geom):
    polys = [geom] if geom.geom_type == "Polygon" else list(geom.geoms)
    return [r for p in polys for r in [p.exterior, *(i for i in p.interiors if Polygon(i).area > 500)]]


def fabric(pid, kind, base, ink):
    art = {
        0: f'<path d="M0 4H16M0 12H16" stroke="{ink}" stroke-width="2.2"/>',
        1: f'<circle cx="4" cy="4" r="2.1" fill="{ink}"/><circle cx="12" cy="12" r="2.1" fill="{ink}"/>',
        2: f'<path d="M0 0H8V16H0Z" fill="{ink}" opacity=".32"/><path d="M0 0H16V8H0Z" fill="{ink}" opacity=".32"/>',
        3: f'<path d="M8 2.5L10 8L8 13.5L6 8ZM2.5 8L8 6L13.5 8L8 10Z" fill="{ink}"/>',
        4: f'<path d="M-2 6L4 0M-2 14L14 -2M2 18L18 2M10 18L18 10" stroke="{ink}" stroke-width="1.7"/>',
        5: f'<path d="M0 11L4 5L8 11L12 5L16 11" fill="none" stroke="{ink}" stroke-width="1.9"/>',
    }[kind]
    return (f'<pattern id="{pid}" width="16" height="16" patternUnits="userSpaceOnUse">'
            f'<path d="M0 0H16V16H0Z" fill="{base}"/>{art}</pattern>')


# ---------- the cloth ----------
def draw(merged, waiting, theme, mobile):
    c = THEMES[theme]
    total = len(merged) + len(waiting)
    if mobile:
        W, H, size, grid = 640, 800, 78, (52, 408, 536, 340)
        strokes = word("Satyam", 62, 164, size * .84) + word("Mishra", 62, 310, size * .84)
    else:
        W, H, size, grid = 1200, 440, 82, (680, 52, 470, 336)
        strokes = word("Satyam", 78, 180, size * .84) + word("Mishra", 78, 332, size * .84)
    width = size * .215

    gx, gy, gw, gh = grid
    rows = 1
    while math.ceil(total / rows) * (gh / rows) > gw:
        rows += 1
    cols, cell = math.ceil(total / rows), gh / rows
    gx += (gw - cols * cell) / (2 if mobile else 1)

    patches = []
    for i, pr in enumerate(merged + waiting):
        rnd = random.Random(f"{pr['repo']}#{pr['number']}")
        # sewn from the right, so the next patches wait beside the name
        cx = gx + (cols - 1 - i // rows + .5) * cell
        cy = gy + (i % rows + .5) * cell
        half = cell * .41
        shape = box(cx - half * rnd.uniform(.93, 1.04), cy - half * rnd.uniform(.93, 1.04),
                    cx + half * rnd.uniform(.93, 1.04), cy + half * rnd.uniform(.93, 1.04))
        patches.append((pr, rotate(shape, rnd.uniform(-5, 5)), rnd, i < len(merged)))

    out, defs = [], []
    defs.append(f'<pattern id="weave" width="4" height="4" patternUnits="userSpaceOnUse"><path d="M0 1H2M2 3H4M1 2V4M3 0V2" '
                f'stroke="{c["weave"]}" stroke-width=".9" opacity="{c["weave_o"] * 2}"/></pattern>'
                f'<radialGradient id="fall" cx=".45" cy=".4" r=".85"><stop offset=".45" stop-color="{c["edge"]}" stop-opacity="0"/>'
                f'<stop offset="1" stop-color="{c["edge"]}"/></radialGradient>')
    out.append(f'<rect width="{W}" height="{H}" rx="14" fill="{c["cloth"]}"/><rect width="{W}" height="{H}" rx="14" fill="url(#fall)"/>'
               f'<rect width="{W}" height="{H}" rx="14" fill="url(#weave)"/>')

    # quilting: running stitch that echoes the name and the patches
    name = unary_union([LineString(s).buffer(width / 2) for s in strokes])
    sewn = unary_union([name.buffer(9).buffer(-2), *(p.buffer(cell * .12) for _, p, _, _ in patches)])
    field = box(26, 26, W - 26, H - 26)
    ripples = []
    for k in range(40):
        level = sewn.buffer(9 + 13 * k)
        parts = [line for r in rings(level) for line in lines_of(r.simplify(.5).intersection(field))]
        parts = [p for p in parts if LineString(p).length > 16]
        if not parts and k > 2:
            break
        ripples += [d(p) for p in parts]
    out.append(f'<path d="{"".join(ripples)}" fill="none" stroke="{c["shadow"]}" stroke-opacity="{c["shadow_o"] * .6:.2f}" '
               f'stroke-width="2" stroke-dasharray="8 5.5" transform="translate(.7 1.3)"/>'
               f'<path d="{"".join(ripples)}" fill="none" stroke="{c["ripple"]}" stroke-opacity="{c["ripple_o"]}" '
               f'stroke-width="1.7" stroke-dasharray="8 5.5"/>')
    out.append(f'<rect x="13" y="13" width="{W - 26}" height="{H - 26}" rx="7" fill="none" stroke="{c["hem"]}" stroke-width="2.2" '
               f'stroke-dasharray="13 7" stroke-linecap="round" opacity=".75"/>')

    # patches
    used = {}
    for i, (pr, shape, rnd, done) in enumerate(patches):
        pts = list(shape.exterior.coords)[:-1]
        if not done:
            out.append(f'<path d="{d(pts, True)}" fill="{c["cloth"]}" fill-opacity=".55" stroke="{c["chalk"]}" '
                       f'stroke-opacity="{c["chalk_o"]}" stroke-width="1.8" stroke-dasharray="3 3.5"/>')
            continue
        dyes = DYES.get(pr["repo"]) or [OTHER_DYES[sum(map(ord, pr["repo"])) % len(OTHER_DYES)]]
        key = (rnd.choice(dyes), (i * 5 + pr["number"]) % 6)
        if key not in used:
            used[key] = f"f{len(used)}"
            defs.append(fabric(used[key], key[1], *key[0]))
        ring, stitches, at = shape.exterior, "", 3.0
        while at < ring.length:
            a, b = ring.interpolate(at), ring.interpolate(min(at + .5, ring.length))
            tx, ty = b.x - a.x, b.y - a.y
            n = math.hypot(tx, ty) or 1
            tx, ty = tx / n, ty / n
            stitches += f"M{a.x + ty * 2.4 - tx:.1f} {a.y - tx * 2.4 - ty:.1f}L{a.x - ty * 4.4 + tx:.1f} {a.y + tx * 4.4 + ty:.1f}"
            at += 8.2
        out.append(f'<g class="p" style="animation-delay:{1.3 + i * .06:.2f}s">'
                   f'<path d="{d(pts, True)}" fill="{c["shadow"]}" fill-opacity="{c["shadow_o"]}" transform="translate(1.6 3)"/>'
                   f'<path d="{d(pts, True)}" fill="url(#{used[key]})"/><path d="{d(pts, True)}" fill="url(#weave)"/>'
                   f'<path d="{stitches}" stroke="{c["whip"]}" stroke-width="1.7" stroke-linecap="round"/></g>')

    # name
    body = "".join(d(s) for s in strokes)
    corners = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{width / 2:.1f}"/>'
                      for s in strokes if len(s) == 5 for x, y in s[1:-1])  # the M
    masks = []
    for i, s in enumerate(strokes):
        length = LineString(s).length + 4
        masks.append(f'<path class="w" d="{d(s)}" stroke-dasharray="{length:.0f}" '
                     f'style="--l:{length:.0f};animation-delay:{i * .07:.2f}s"/>')
    defs.append(f'<mask id="sew" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">'
                f'<g fill="none" stroke="#fff" stroke-width="{width + 8:.1f}" stroke-linejoin="round">{"".join(masks)}</g></mask>')
    out.append(f'<g mask="url(#sew)" fill="none" stroke-linejoin="round">'
               f'<path d="{body}" stroke="{c["shadow"]}" stroke-opacity="{c["shadow_o"]}" stroke-width="{width + 2:.1f}" transform="translate(1.8 3.4)"/>'
               f'<path d="{body}" stroke="{c["under"]}" stroke-width="{width:.1f}"/>'
               f'<g fill="{c["thread"]}" stroke="none">{corners}</g>'
               f'<path d="{body}" stroke="{c["thread"]}" stroke-width="{width:.1f}" stroke-dasharray="2.5 .8"/>'
               f'<path d="{body}" stroke="{c["shine"]}" stroke-opacity=".28" stroke-width="{width * .3:.1f}" stroke-dasharray="2.5 .8" '
               f'transform="translate(-1.5 -2)"/></g>')

    # the red thread runs under the name to the next patch
    x0, y0 = (62, 356) if mobile else (80, 376)
    x1 = 400 if mobile else 520
    goal = min((p.centroid for _, p, _, done in patches if not done),
               key=lambda p: math.hypot(p.x - x1, p.y - y0), default=patches[-1][1].centroid)
    curve = f"M{x0} {y0}C{x0 + 140} {y0 - 14} {x1 - 140} {y0 + 14} {x1} {y0 - 2}"
    if not mobile:
        curve += f"S{goal.x - 70:.0f} {goal.y + 26:.0f} {goal.x - 12:.0f} {goal.y + 6:.0f}"
    defs.append(f'<mask id="run" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><path class="r" d="{curve}" '
                f'pathLength="100" stroke-dasharray="100" fill="none" stroke="#fff" stroke-width="12"/></mask>')
    out.append(f'<g mask="url(#run)" fill="none" stroke-linecap="round" stroke-dasharray="11 7.5"><path d="{curve}" stroke="{c["shadow"]}" '
               f'stroke-opacity="{c["shadow_o"]}" stroke-width="3.6" transform="translate(1 2)"/>'
               f'<path d="{curve}" stroke="{c["red"]}" stroke-width="3.6"/></g>')
    needle = ('<path d="M-6 -2.6Q-10 0 -6 2.6L46 .5V-.5Z" fill="{0}" fill-opacity="{1}" transform="translate(1.5 3.5)"/>'
              '<path d="M-6 -2.6Q-10 0 -6 2.6L46 .5V-.5Z" fill="#c3c8d1"/><path d="M-5 -1.6L46 -.4V0L-5 0Z" fill="#fff"/>'
              '<path d="M-5.5 0H1" stroke="{2}" stroke-width="1.7" stroke-linecap="round"/>').format(c["shadow"], c["shadow_o"], c["red"])
    out.append(f'<g class="n" style="offset-path:path(\'{curve}\')">{needle}</g>')

    css = (".p{animation:p .45s cubic-bezier(.2,.9,.3,1.2) both;transform-box:fill-box;transform-origin:center}"
           "@keyframes p{from{opacity:0;transform:translateY(-10px) scale(1.12)}}"
           ".w{animation:w .75s ease-in-out both}@keyframes w{from{stroke-dashoffset:var(--l)}to{stroke-dashoffset:0}}"
           ".r{animation:r 3s 1.2s ease-in-out both}@keyframes r{from{stroke-dashoffset:100}to{stroke-dashoffset:0}}"
           ".n{offset-distance:100%;offset-rotate:auto;animation:n 3s 1.2s ease-in-out both}@keyframes n{from{offset-distance:0}}"
           "@media(prefers-reduced-motion:reduce){.p,.w,.r,.n{animation:none}}")
    label = f"Satyam Mishra, sewn on cloth. {len(merged)} patches, one for every merged pull request."
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{label}"><style>{css}</style>'
            f'<defs>{"".join(defs)}<clipPath id="clip"><rect width="{W}" height="{H}" rx="14"/></clipPath></defs>'
            f'<g clip-path="url(#clip)">{"".join(out)}</g></svg>\n')


def fetch(kind):
    found, page = [], 1
    while True:
        url = (f"https://api.github.com/search/issues?q=author:{USER}+is:pr+is:public+is:{kind}+-user:{USER}"
               f"&sort=created&order=asc&per_page=100&page={page}")
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-cloth"}
        if os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as res:
            data = json.load(res)
        if data.get("incomplete_results"):
            sys.exit("GitHub returned an incomplete list, keeping the old cloth")
        found += [dict(repo=i["repository_url"].split("/repos/")[1], number=i["number"],
                       merged=i["pull_request"].get("merged_at") or "") for i in data["items"]]
        if len(found) >= data["total_count"] or not data["items"]:
            return found
        page += 1


def tally(merged):
    """The line under the cloth: how many patches each project has."""
    parts = [f'<a href="https://github.com/{repo}/pulls?q=is%3Apr+is%3Amerged+author%3A{USER}">{NAMES.get(repo, repo.split("/")[1])}</a> {n}'
             for repo, n in Counter(p["repo"] for p in merged).most_common()]
    return f"<b>{len(merged)} patches so far:</b> " + " · ".join(parts)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf-8") as f:
            prs = json.load(f)
    else:
        prs = dict(merged=fetch("merged"), open=fetch("open"))
    prs["merged"].sort(key=lambda p: p["merged"])
    if not prs["merged"]:
        sys.exit("No merged pull requests found, keeping the old cloth")
    for theme in THEMES:
        for mobile in (False, True):
            path = f"cloth-{theme}{'-mobile' if mobile else ''}.svg"
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(draw(prs["merged"], prs["open"], theme, mobile))
            print(path, os.path.getsize(path) // 1024, "KB")
    with open("README.md", encoding="utf-8") as f:
        readme = f.read()
    line = tally(prs["merged"])
    readme = re.sub(r"(<!-- tally -->).*?(<!-- /tally -->)", lambda m: m[1] + line + m[2], readme, flags=re.S)
    with open("README.md", "w", encoding="utf-8", newline="\n") as f:
        f.write(readme)
    print(len(prs["merged"]), "sewn,", len(prs["open"]), "waiting")
