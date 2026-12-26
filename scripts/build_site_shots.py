"""Turn the app stills from scripts/capture_site_shots.mjs into the website's pictures.

Reads .build/site-shots/<language>/<name>.png (2x captures of the design build) and writes
site/assets/shots/<language>/<name>.webp, plus site/assets/shots/shots.js, which gives each
picture's pixel size so the page can reserve its space before it loads. The width and height
written on each picture in site/index.html (the Chinese ones, shown before any script runs) are
set from the same sizes.

    python -I scripts/build_site_shots.py [--check]

--check reads nothing new: it only confirms that every language has every picture, and that the
sizes file and the page's markup match the pictures on disk.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / ".build" / "site-shots"
OUT = REPO / "site" / "assets" / "shots"
PAGE = REPO / "site" / "index.html"
LANGUAGES = ("zh-CN", "en", "de", "es", "fr", "ja", "ko", "pt-BR", "ru")
NAMES = (
    "overview", "exit", "guard", "deck-a", "deck-b", "tiers",
    "capture", "routing", "latency", "alerts", "palette", "letter",
    "sources", "deck-bastion",
)
QUALITY = 90
IMG = re.compile(r"<img\b[^>]*>")


def sizes_from_disk() -> dict[str, dict[str, list[int]]]:
    sizes: dict[str, dict[str, list[int]]] = {}
    for lang in LANGUAGES:
        sizes[lang] = {}
        for name in NAMES:
            path = OUT / lang / f"{name}.webp"
            if not path.is_file():
                raise SystemExit(f"missing {path.relative_to(REPO)}")
            with Image.open(path) as im:
                sizes[lang][name] = [im.width, im.height]
    return sizes


def write_sizes(sizes: dict[str, dict[str, list[int]]]) -> str:
    body = json.dumps(sizes, separators=(",", ":"), sort_keys=True)
    return (
        "/* Tesseract website · the pixel size of each picture of the app, by language "
        "(written by scripts/build_site_shots.py). */\n"
        f"window.TESSERACT_SHOTS = {body};\n"
    )


def sync_markup(page: str, sizes: dict[str, list[int]]) -> str:
    """Set width and height on every <img data-shot="…"> from the Chinese pictures."""

    def fix(m: re.Match[str]) -> str:
        tag = m.group(0)
        name = re.search(r'data-shot="([^"]+)"', tag)
        if not name or name.group(1) not in sizes:
            return tag
        w, h = sizes[name.group(1)]
        tag = re.sub(r'\swidth="\d+"', f' width="{w}"', tag)
        return re.sub(r'\sheight="\d+"', f' height="{h}"', tag)

    return IMG.sub(fix, page)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    sizes_file = OUT / "shots.js"
    if args.check:
        sizes = sizes_from_disk()
        page = PAGE.read_text(encoding="utf-8")
        ok = True
        if not sizes_file.is_file() or sizes_file.read_text(encoding="utf-8") != write_sizes(sizes):
            print("shots.js does not match the pictures; run without --check")
            ok = False
        if sync_markup(page, sizes["zh-CN"]) != page:
            print("index.html picture sizes do not match the pictures; run without --check")
            ok = False
        if ok:
            print(f"ok: {len(LANGUAGES)} languages x {len(NAMES)} pictures")
        return 0 if ok else 1
    total = 0
    for lang in LANGUAGES:
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        for name in NAMES:
            src = SRC / lang / f"{name}.png"
            if not src.is_file():
                raise SystemExit(f"missing {src.relative_to(REPO)}; run scripts/capture_site_shots.mjs")
            dst = OUT / lang / f"{name}.webp"
            with Image.open(src) as im:
                im.convert("RGB").save(dst, "WEBP", quality=QUALITY, method=6)
            total += dst.stat().st_size
    sizes = sizes_from_disk()
    sizes_file.write_text(write_sizes(sizes), encoding="utf-8", newline="\n")
    page = PAGE.read_text(encoding="utf-8")
    PAGE.write_text(sync_markup(page, sizes["zh-CN"]), encoding="utf-8", newline="\n")
    print(f"wrote {len(LANGUAGES) * len(NAMES)} pictures, {total / 1048576:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
