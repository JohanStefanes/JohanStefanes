"""Fetch the GitHub contribution calendar and write docs/contrib.json + docs/contrib.svg.

The SVG is a clean isometric 3D grid (no text) whose bars grow in on load;
docs/index.html renders the same data interactively with Three.js.
Usage: GITHUB_TOKEN=... python scripts/contrib3d.py <username>  (or --demo for offline test data)
"""
import json
import math
import os
import random
import sys
import urllib.request
from datetime import date, timedelta

QUERY = """query($login:String!){user(login:$login){contributionsCollection{contributionCalendar{
weeks{contributionDays{date contributionCount weekday}}}}}}"""

# Low -> high activity (GitHub greens)
PALETTE = ["#2d333b", "#0e4429", "#006d32", "#26a641", "#39d353", "#7ee787"]


def fetch(login: str) -> list[list[dict]]:
    token = os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "contrib3d"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if "errors" in body:
        raise SystemExit(f"GraphQL error: {body['errors']}")
    weeks = body["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [[{"d": day["date"], "c": day["contributionCount"], "w": day["weekday"]} for day in wk["contributionDays"]] for wk in weeks]


def demo() -> list[list[dict]]:
    rnd = random.Random(1)
    start = date(2025, 11, 30)
    weeks = []
    for w in range(53):
        weeks.append([{"d": (start + timedelta(days=w * 7 + d)).isoformat(), "c": max(0, int(rnd.gauss(3, 6))), "w": d} for d in range(7)])
    return weeks


def thresholds(counts: list[int]) -> list[int]:
    # quantiles of active days, so one huge day doesn't flatten the rest
    nz = sorted(c for c in counts if c > 0) or [1]
    return [nz[int(q * (len(nz) - 1))] for q in (0.25, 0.5, 0.75, 0.92)]


def level(c: int, th: list[int]) -> int:
    return 0 if c == 0 else 1 + sum(c > t for t in th)


def shade(hex_color: str, f: float) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * f), int(g * f), int(b * f))


def svg(weeks: list[list[dict]]) -> str:
    s = 9.0                      # half-width of a cell top in px
    hmax = 70.0                  # tallest bar in px
    cos, sin = s, s * 0.5        # isometric step per grid unit
    cells = [(w, day["w"], day["c"]) for w, wk in enumerate(weeks) for day in wk]
    top = max([c for _, _, c in cells] + [1])
    th = thresholds([c for _, _, c in cells])
    ox, oy = 7 * cos + 10, hmax + 20
    width = int(ox + len(weeks) * cos + 20)
    height = int(oy + (len(weeks) + 7) * sin + 20)
    parts = []
    # back-to-front so nearer bars overdraw farther ones
    for w, d, c in sorted(cells, key=lambda t: (t[0] + t[1], t[0])):
        lv = level(c, th)
        h = 2.0 if c == 0 else 4 + hmax * math.log1p(c) / math.log1p(top)
        x, y = ox + (w - d) * cos, oy + (w + d) * sin
        col = PALETTE[lv]
        topf = f"{x},{y - h} {x + cos},{y - h + sin} {x},{y - h + 2 * sin} {x - cos},{y - h + sin}"
        left = f"{x - cos},{y - h + sin} {x},{y - h + 2 * sin} {x},{y + 2 * sin} {x - cos},{y + sin}"
        right = f"{x + cos},{y - h + sin} {x},{y - h + 2 * sin} {x},{y + 2 * sin} {x + cos},{y + sin}"
        delay = (w + d) * 0.025
        parts.append(
            f'<g class="b" style="animation-delay:{delay:.3f}s">'
            f'<polygon points="{left}" fill="{shade(col, 0.72)}"/>'
            f'<polygon points="{right}" fill="{shade(col, 0.52)}"/>'
            f'<polygon points="{topf}" fill="{col}"/></g>'
        )
    style = (
        ".b{transform-box:fill-box;transform-origin:50% 100%;transform:scaleY(0);"
        "animation:grow .9s cubic-bezier(.2,.8,.2,1) forwards}"
        "@keyframes grow{to{transform:scaleY(1)}}"
        "@media (prefers-reduced-motion:reduce){.b{animation:none;transform:none}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="3D contribution graph"><style>{style}</style>{"".join(parts)}</svg>'
    )


def stl(weeks: list[list[dict]]) -> str:
    """ASCII STL: one floor slab plus one box per active day (GitHub renders ```stl blocks in 3D)."""
    cells = [(w, day["w"], day["c"]) for w, wk in enumerate(weeks) for day in wk]
    top = max([c for _, _, c in cells] + [1])
    out = ["solid contributions"]

    def box(x0, y0, z0, x1, y1, z1):
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        faces = [((4, 5, 6), (4, 6, 7), (0, 0, 1)), ((0, 2, 1), (0, 3, 2), (0, 0, -1)), ((0, 1, 5), (0, 5, 4), (0, -1, 0)),
                 ((2, 3, 7), (2, 7, 6), (0, 1, 0)), ((1, 2, 6), (1, 6, 5), (1, 0, 0)), ((3, 0, 4), (3, 4, 7), (-1, 0, 0))]
        for a, b, n in faces:
            for tri in (a, b):
                out.append("facet normal %d %d %d\nouter loop" % n)
                out.extend("vertex %g %g %g" % v[i] for i in tri)
                out.append("endloop\nendfacet")

    rows = max(len(wk) for wk in weeks)
    box(-0.1, -0.1, -0.3, len(weeks) - 0.1, rows - 0.1, 0)  # floor
    for w, d, c in cells:
        if c:
            h = round(0.4 + 9 * math.log1p(c) / math.log1p(top), 2)
            box(w + 0.05, (rows - 1 - d) + 0.05, 0, w + 0.85, (rows - 1 - d) + 0.85, h)
    out.append("endsolid contributions")
    return "\n".join(out)


def main() -> None:
    weeks = demo() if "--demo" in sys.argv else fetch(sys.argv[1])
    assert len(weeks) >= 52 and all(len(wk) <= 7 for wk in weeks), "unexpected calendar shape"
    os.makedirs("docs", exist_ok=True)
    with open("docs/contrib.json", "w") as f:
        json.dump(weeks, f, separators=(",", ":"))
    with open("docs/contrib.svg", "w") as f:
        f.write(svg(weeks))
    model = stl(weeks)
    with open("docs/contrib.stl", "w") as f:
        f.write(model)
    with open("README.md") as f:
        readme = f.read()
    start, end = "<!-- contrib3d:start -->", "<!-- contrib3d:end -->"
    assert start in readme and end in readme, "README markers missing"
    head, rest = readme.split(start, 1)
    with open("README.md", "w") as f:
        f.write(f"{head}{start}\n```stl\n{model}\n```\n{end}{rest.split(end, 1)[1]}")
    print(f"{sum(len(w) for w in weeks)} days written")


if __name__ == "__main__":
    main()
