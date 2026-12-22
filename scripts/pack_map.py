"""Validate the simulation and pack it into a standalone browser file. Standard library only."""
import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
BASE = "https://townesbrownt.github.io/rf-drone-sentinel/"


def uri(mime, data):
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def build():
    raw = (DOCS / "demo/locate.json").read_bytes()
    data = json.loads(raw)
    if not data["note"].startswith("SIMULATION") or len(data["links"]) != 2 or len(data["sensors"]) != 5:
        raise ValueError("Expected the published two-link simulation")
    if {(tr["link"], tr["role"]) for tr in data["tracks"]} != {
        (link, role) for link in (0, 1) for role in ("pilot", "drone")
    }:
        raise ValueError("Missing simulation track")
    for rows in [data["fixes"], *(tr["hist"] for tr in data["tracks"])]:
        if not rows or any(a[0] > b[0] for a, b in zip(rows, rows[1:])):
            raise ValueError("Replay observations must be ordered")
    html = (DOCS / "locate.html").read_text(encoding="utf-8")
    for name in ("instrument.css", "tracks.css"):
        css = (DOCS / name).read_text(encoding="utf-8")
        # Use system fallback fonts so the single file needs no font distribution.
        css = "\n".join(line for line in css.splitlines() if not line.startswith("@font-face"))
        html = html.replace(f'<link rel="stylesheet" href="{name}">', f"<style>{css}</style>")
    for name in ("index.html", "try.html"):
        html = html.replace(f'href="{name}"', f'href="{BASE}{name}"')
    html = html.replace('href="locate.html"', 'href="#map"')
    html = html.replace('src="plate.svg"', 'src="' + uri("image/svg+xml", (DOCS / "plate.svg").read_bytes()) + '"')
    script = (DOCS / "tracks-view.mjs").read_text(encoding="utf-8")
    bench = (DOCS / "acceptance.mjs").read_text(encoding="utf-8")
    bench = bench.replace("./try/health.js", uri("text/javascript", (DOCS / "try/health.js").read_bytes()))
    script = script.replace("./acceptance.mjs", uri("text/javascript", bench.encode()))
    script = script.replace("./tracks.mjs", uri("text/javascript", (DOCS / "tracks.mjs").read_bytes()))
    script = script.replace("demo/locate.json", uri("application/json", raw))
    html = html.replace('<script type="module" src="tracks-view.mjs"></script>',
                        '<script type="module">' + script + '</script>')
    if "data:application/json" not in html or "data:text/javascript" not in html:
        raise ValueError("Map import layout changed")
    return html


if __name__ == "__main__":
    target = ROOT / "build" / "Sentinel-map.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(build(), encoding="utf-8", newline="\n")
    print("Simulation checks passed. Open", target)
