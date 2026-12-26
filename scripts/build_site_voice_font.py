"""Cut the website's kai, "Tesseract Kai", from LXGW WenKai GB Screen.

The website (site/) speaks in the same zh voice as the app (ui/tools/zh_voice_font.py): a
handwritten kai, 霞鹜文楷 GB 屏幕阅读版, LXGW WenKai GB Screen 1.530 (SIL OFL 1.1,
https://github.com/lxgw/LxgwWenKai-Screen). The site needs only its voice words (构建中), so
this tool collects every CJK character inside an element of site/index.html whose class list
has `voice`, cuts the font to them and writes:

    site/assets/fonts/tesseract-kai-site.woff2   the subset, WOFF2
    site/assets/fonts/OFL-tesseract-kai.txt      the upstream OFL.txt, byte for byte
    site/assets/site.css                         the unicode-range of the Tesseract Kai @font-face

Like the app's subset, it keeps the horizontal layout only (the vertical features and tables
are dropped: the site sets no vertical text).

Usage (a Python with fontTools and brotli):

    python -I scripts/build_site_voice_font.py [--source <ttf>] [--check]

Re-run it whenever a voice word in site/index.html changes. --check writes nothing and exits
1 when a file is not what this tool would write.

Names: a Modified Version may not keep a Reserved Font Name ('霞鹜', '霞鶩', '落霞孤鹜',
'落霞孤鶩', 'LXGW'), so the identifying name records are written again as "Tesseract Kai"
(the app's tool does the same); copyright, version, designer and licence records are kept.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE = REPO / "site"
HTML = SITE / "index.html"
CSS = SITE / "assets" / "site.css"
WOFF2 = SITE / "assets" / "fonts" / "tesseract-kai-site.woff2"
LICENSE = SITE / "assets" / "fonts" / "OFL-tesseract-kai.txt"
DEFAULT_SOURCE = REPO / ".build" / "fonts-download" / "lxgw-wenkai-screen-v1.530" / "LXGWWenKaiGBScreen.ttf"
SOURCE = {
    "name": "LXGW WenKai GB Screen",
    "version": "1.530",
    "url": "https://github.com/lxgw/LxgwWenKai-Screen",
    # the same pins as ui/tools/zh_voice_font.py: another file is refused
    "ttf_sha256": "0df4009ac9dce6eb3b8cb4c4e90de67bb9745e8992a255c03a58dd5fe3f1e503",
    "ofl_sha256": "ba38832f9d7e0ad601a1ab90d58f251ba957532885ef80dca050a611962fd8b6",
}
VOICE_CLASSES = {"voice"}
FAMILY = "Tesseract Kai"
STYLE = "Regular"
FULL_NAME = "Tesseract Kai Regular"
POSTSCRIPT_NAME = "TesseractKai-Regular"
RESERVED_FONT_NAMES = ("霞鹜", "霞鶩", "落霞孤鹜", "落霞孤鶩", "LXGW")
IDENTIFYING_IDS = frozenset({1, 2, 3, 4, 6, 16, 17, 18, 20, 21, 22, 25})
VERTICAL_FEATURES = frozenset({"valt", "vchw", "vert", "vhal", "vkrn", "vpal", "vrt2"})
VERTICAL_TABLES = ("vhea", "vmtx", "VORG")
DESCRIPTION_ID = 10
SAMPLE_TEXT_ID = 19
KAI_RULE = re.compile(
    r'(@font-face\s*\{[^}]*url\("fonts/' + re.escape(WOFF2.name) + r'"\)[^}]*?unicode-range:\s*)([^;]*)(;)'
)


def in_voice(cp: int) -> bool:
    # CJK Symbols and Punctuation, CJK Unified Ideographs (+ Ext. A), Halfwidth and Fullwidth Forms
    return 0x3000 <= cp <= 0x303F or 0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF or 0xFF00 <= cp <= 0xFFEF


class VoiceText(HTMLParser):
    """Collects the text inside elements whose class list names a voice class."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[bool] = []
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        classes = set((dict(attrs).get("class") or "").split())
        self.stack.append(bool(classes & VOICE_CLASSES) or (bool(self.stack) and self.stack[-1]))

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if self.stack and self.stack[-1]:
            self.parts.append(data)


def wanted_codepoints() -> list[int]:
    parser = VoiceText()
    parser.feed(HTML.read_text(encoding="utf-8"))
    return sorted({ord(ch) for ch in "".join(parser.parts) if in_voice(ord(ch))})


def unicode_range(codepoints: list[int]) -> str:
    return ", ".join(f"U+{cp:04X}" for cp in codepoints)


def rename(name_table, codepoints: list[int]) -> None:
    digest = hashlib.sha256(",".join(f"{c:04X}" for c in codepoints).encode("ascii")).hexdigest()[:8].upper()
    records = {
        1: FAMILY,
        2: STYLE,
        3: f"{FULL_NAME}; {SOURCE['version']}; site subset {digest}",
        4: FULL_NAME,
        6: POSTSCRIPT_NAME,
        DESCRIPTION_ID: (f"{FAMILY} is {SOURCE['name']} {SOURCE['version']} ({SOURCE['url']}) cut to the "
                         "characters of the Tesseract website's voice and renamed: a Modified Version "
                         "under the SIL Open Font License 1.1."),
    }
    drop = IDENTIFYING_IDS | {DESCRIPTION_ID, SAMPLE_TEXT_ID}
    name_table.names = [r for r in name_table.names if r.nameID not in drop]
    for name_id, text in records.items():
        name_table.setName(text, name_id, 3, 1, 0x409)


def build(source: bytes, wanted: list[int]) -> tuple[bytes, list[int], list[int]]:
    from fontTools import subset
    from fontTools.ttLib import TTFont

    font = TTFont(io.BytesIO(source), recalcTimestamp=False)
    cmap = font.getBestCmap()
    present = [c for c in wanted if c in cmap]
    missing = [c for c in wanted if c not in cmap]
    options = subset.Options()
    options.layout_features = [f for f in options.layout_features if f not in VERTICAL_FEATURES]
    options.drop_tables = [*options.drop_tables, *VERTICAL_TABLES]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.flavor = "woff2"
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=present)
    subsetter.subset(font)
    rename(font["name"], present)
    font.flavor = "woff2"
    out = io.BytesIO()
    font.save(out)
    data = out.getvalue()

    check = TTFont(io.BytesIO(data))
    if sorted(check.getBestCmap()) != present:
        raise RuntimeError("the subset's cmap is not the requested character set")
    for rec in check["name"].names:
        if rec.nameID in IDENTIFYING_IDS and any(r.casefold() in rec.toUnicode().casefold() for r in RESERVED_FONT_NAMES):
            raise RuntimeError(f"a Reserved Font Name is left in name record {rec.nameID}")
    return data, present, missing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    if not args.source.is_file():
        print(f"source font not found: {args.source}", file=sys.stderr)
        return 2
    license_src = args.source.parent / "OFL.txt"
    if not license_src.is_file():
        print(f"OFL.txt not found beside the source: {license_src}", file=sys.stderr)
        return 2

    source_bytes = args.source.read_bytes()
    license_bytes = license_src.read_bytes()
    for what, blob, pin in (("font", source_bytes, SOURCE["ttf_sha256"]), ("OFL.txt", license_bytes, SOURCE["ofl_sha256"])):
        digest = hashlib.sha256(blob).hexdigest()
        if digest != pin:
            print(f"the {what} has sha256 {digest}, not the pinned {SOURCE['name']} {SOURCE['version']} one ({pin})",
                  file=sys.stderr)
            return 2

    wanted = wanted_codepoints()
    data, present, missing = build(source_bytes, wanted)
    css = CSS.read_text(encoding="utf-8")
    new_css, n = KAI_RULE.subn(lambda m: m.group(1) + unicode_range(present) + m.group(3), css)
    if n != 1:
        print("site.css has no Tesseract Kai @font-face with a unicode-range to update", file=sys.stderr)
        return 2

    stale = []
    for path, content in ((WOFF2, data), (LICENSE, license_bytes), (CSS, new_css.encode("utf-8"))):
        if not path.is_file() or path.read_bytes() != content:
            stale.append(path)
            if not args.check:
                path.write_bytes(content)
    print(f"characters: {len(present)} ({''.join(chr(c) for c in present)})")
    print(f"woff2: {len(data)} bytes")
    if missing:
        print("not in the source font: " + " ".join(f"U+{c:04X}" for c in missing), file=sys.stderr)
        return 3
    if args.check:
        for path in stale:
            print(f"stale: {path.relative_to(REPO)}")
        return 1 if stale else 0
    for path in stale:
        print(f"written: {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
