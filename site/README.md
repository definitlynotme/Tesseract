# Tesseract website

A static page with no build step: `index.html`, plus `assets/` (styles, scripts, fonts, the favicon and the pictures of the app).

## Design

- It uses the app's design language (`ui/DESIGN.md`, `ui/css/tokens.css`): one light theme, ink, one dark-blue accent and hairlines by role. Emphasis comes from type first, and the motion lands and stops. Nothing loops while the page is still, and `prefers-reduced-motion` shows every final state at once.
- The hierarchy is in the page's structure, not in depth. In order:
  1. The opening.
  2. The tiers: the Tiers page, with each tier's place under its tab (where it stands, not what to put in it).
  3. Fallback: the fallback order before and after Vanguard stops, with a switch to try it.
  4. Bastion, the heart of it: an animation of nodes coming down from public sources, each tried for real, the working ones settling into the pool; then the app's own sources list and its overview while Bastion refills.
  5. Exit and kill switch, side by side.
  6. Traffic capture and routing.
  7. The protocols, set as type.
  8. The nine languages: the in-app letter, readable in each.
  9. A few details: search and commands, the latency limit, notices.
  10. The download table: platforms not built yet are marked 构建中.
  11. The FAQ.
- The opening carries the 「豁然」 idea in its drawing, not its words. The name, what it is and the download stand on the page's left edge from the first frame, without the tier names (they mean nothing yet); on a narrow screen they stand at the top. To their right (below them on a narrow screen), a narrow passage the height of the window, with a light at its far end. Scrolling walks the passage: it opens onto a horizon, and the app's own window comes up out of the opening and widens to its full size.
- Motion is part of the telling, and each piece plays once and stops: the opening follows the scroll; the tiers light up in order and settle on the first; the fallback order steps down and back; Bastion fills its pool; the letter passes through its nine languages; words and pictures arrive line by line. Nothing loops while the page is still.
- The pictures are the app itself: its real pages, cut from the UI's design build with its demo data (no user's data), in the visitor's language. Nothing is taken from the film or the X posts.
- The copy is neutral and official: plain declarative sentences with the product or the feature as the subject, the app's own terms, no imagery or personification. It does not boast or promise. Each tier is described by its place in the order; only Bastion's contents (collected from public sources) are stated as fact. Details and cautions go in the FAQ.

## Files

| File | What it is |
|---|---|
| `index.html` | The page. Its text is the Chinese (`zh-CN`); every text element carries a `data-i` key (`data-i-alt` for a picture's description). |
| `assets/i18n.js` | The words in the app's nine languages, keyed like the markup. Terms and the size unit follow the app's own locales. |
| `assets/boot.js` | Runs in `<head>` before the first paint and picks the language: `?lang=`, then the visitor's earlier choice, then the browser's languages, else English. |
| `assets/site.js` | The opening, the pictures, the tiers' order, the fallback switch, the Bastion animation, the letter's languages, the language menu, dates and sizes in each language's format, and the latest release from the GitHub API. |
| `assets/site.css` | The styles. |
| `assets/shots/<language>/*.webp` | Fourteen pictures of the app per language, at 2x. `assets/shots/shots.js` gives their pixel sizes. |
| `assets/fonts/` | Instrument Sans, Geist Mono and the site's kai subset, all SIL OFL 1.1, each with its licence text. |

## Preview

```powershell
python -m http.server 4310 --bind 127.0.0.1 --directory site
```

Then open <http://127.0.0.1:4310/>. Add `?lang=en` (or `de`, `es`, `fr`, `ja`, `ko`, `pt-BR`, `ru`, `zh-CN`) to see another language.

## The pictures

Take them again whenever the app's pages change. This needs Chrome and the UI's `node_modules` (for `playwright-core`), plus a Python with Pillow:

```powershell
cd ui; node build.mjs --target design --clean; cd ..
```

```powershell
node scripts/capture_site_shots.mjs
```

```powershell
python -I scripts/build_site_shots.py
```

The first command builds the design target. The second takes 2x stills of each page in all nine languages into `.build/site-shots/`. Pass a list such as `zh-CN,en` to take only some languages. The third writes the WebP files and `shots.js`; `--check` confirms that every language has every picture.

Each picture is cut around an element of the app's page, so a longer translation moves the crop with it. Outside Chinese, the demo data's place names are given in English. The sidebar shows the version in `index.html`.

## Each release

The page asks `api.github.com` for the latest release once per visit. If a release newer than the one in `index.html` is out, the page updates the version, date, sizes and download links itself. It builds the links from the version number and the known asset names, never from the API's answer.

The values in `index.html` are only a fallback, shown when that request doesn't come back (for example, where GitHub's API is slow to reach). Update them when convenient:

- the version (in the opening and in the download heading)
- the `datetime` of the date
- the five release URLs (`data-asset`)
- the two sizes (`data-size`), written in MB as the app counts them (1024-based)

After changing the version, take the pictures again so the app's sidebar shows it too.

## The kai subset

The Chinese voice word (构建中) is set in a renamed subset of LXGW WenKai GB Screen, the same face as the app's zh voice. After changing any element with the class `voice` in `index.html`, cut the subset again. This needs a Python with fontTools and brotli; the source font is the one `ui/tools/zh_voice_font.py` pins.

```powershell
py -3.12 -I scripts/build_site_voice_font.py
```

## Deploying

Any static host serves the folder as it is. GitHub Pages without Actions serves only the repository root or `docs/`, so deploy this folder with the `actions/upload-pages-artifact` and `actions/deploy-pages` actions.
