"""Pack every demo page into standalone files that open with a double click. Standard library only.

Usage: python scripts/pack_site.py  ->  build/sentinel-offline/*.html (keep the files together: they link to each other)
"""
import base64
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "build" / "sentinel-offline"
MIME = {".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".png": "image/png",
        ".svg": "image/svg+xml", ".wasm": "application/wasm", ".woff2": "font/woff2"}


def uri(path):
    """The file as a data: address, with everything it refers to already packed inside it."""
    data = script(path).encode() if path.suffix == ".js" else path.read_bytes()
    return f"data:{MIME[path.suffix]};base64," + base64.b64encode(data).decode("ascii")


def script(path):
    text = path.read_text(encoding="utf-8")

    def module(m):  # import ... from "./x.js", and new URL("./x", import.meta.url)
        return m[1] + uri((path.parent / m[2]).resolve()) + m[3]

    text = re.sub(r'(from ")(\.[^"]+)(")', module, text)
    text = re.sub(r'(new URL\(")(\.[^"]+)(", )import\.meta\.url\)', lambda m: module(m) + "location.href)", text)
    # Data files are named relative to the page
    return re.sub(r'(")(demo/[^"]+)(")', lambda m: m[1] + uri(DOCS / m[2]) + m[3], text)


def pack(page):
    html = (DOCS / page).read_text(encoding="utf-8")
    css = re.sub(r"url\(([^)]+)\)", lambda m: f"url({uri(DOCS / m[1])})", (DOCS / "sentinel.css").read_text(encoding="utf-8"))
    html = html.replace('<link rel="stylesheet" href="sentinel.css">', f"<style>{css}</style>")
    html = html.replace('href="favicon.svg"', f'href="{uri(DOCS / "favicon.svg")}"')
    html = re.sub(r'<script type="module" src="([^"]+)"></script>',
                  lambda m: '<script type="module">' + script(DOCS / m[1]) + "</script>", html)
    left = re.findall(r'(?:src|href)="(?!https?:|data:|#)([^"]+)"|from "(\.[^"]+)"', html)
    pages = {p.name for p in DOCS.glob("*.html")}
    if missing := [a or b for a, b in left if (a or b) not in pages]:
        raise ValueError(f"{page} still needs {missing}")
    return html


def main(out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    for page in sorted(DOCS.glob("*.html")):
        (out / page.name).write_text(pack(page.name), encoding="utf-8", newline="\n")
    return out


if __name__ == "__main__":
    print("Open", main() / "index.html")
