# Oko3D website

The page at https://oko3d.com. It is plain HTML and CSS, no build tools.

- `index.html`, `style.css`: the page.
- `licenses.html`: the licences page.
- `de/`, `sl/`: the same pages in German and Slovenian (see Languages below).
- `lang.js`: remembers the language the visitor picks.
- `sitemap.xml`, `robots.txt`: for search engines.
- `CNAME`: the custom domain.
- `viewer/`: the online viewer at https://oko3d.com/viewer/ (see below).
- Screenshots, logo and font are not stored here. The workflow
  `.github/workflows/pages.yml` copies them from `docs/images/` and `assets/`
  when it publishes, so a new screenshot in `docs/images/` updates the site too.

To look at it on your computer, run from the repository folder (the first two
lines need [Node.js](https://nodejs.org) and are only for the viewer):

    npm ci --prefix site/viewer
    sh site/viewer/vendor.sh
    mkdir -p _site/img _site/fonts && cp -r site/. _site/ && rm -rf _site/viewer/node_modules && cp docs/images/*.png assets/icon/oko3d.png _site/img/ && cp assets/fonts/Inter-*.ttf _site/fonts/
    python -m http.server -d _site

and open http://localhost:8000.

## Languages

The site is in English (`/`), German (`/de/`) and Slovenian (`/sl/`). Each
language has its own copy of each page, so search engines index all three; the
`hreflang` links in each page's head and in `sitemap.xml` tie the copies
together. When you change the text of a page, change it in all three.

The EN / DE / SLO switch in the top bar opens the same page in the other
language. `lang.js` remembers the choice (in the browser's localStorage, key
`oko3d-lang`) and opens that language on the next visit. On a first visit to
an English page, a browser set to German or Slovenian goes to its language.

The online viewer is one page for all languages: `viewer/js/i18n.js` has the
German and Slovenian text for everything it shows, keyed by the English text,
and the viewer has its own EN / DE / SLO switch. It uses the same saved choice,
or `?lang=de` in the address (the German and Slovenian pages link it that way).
New text in the viewer goes through `t('...')` and needs a line in `i18n.js`.

## The online viewer

`viewer/` is a smaller Oko3D that runs in the browser. It opens STEP, IGES and
BREP with [occt-import-js](https://github.com/kovacsv/occt-import-js)
(OpenCascade compiled to WebAssembly) and STL, OBJ, PLY, 3MF and glTF with
[three.js](https://threejs.org), which also draws the model. The file is read
on the user's computer and never uploaded or changed.

It looks like the desktop app: the same dark theme colours
(`oko3d/ui/theme/tokens.py`), icons (`assets/ui-icons`), top bar, tool rail
with one panel at a time, floating toolbar, inspector and status bar.

It has the model tree (show, hide, isolate, search), orbit, pan and zoom,
standard views, part size, area and volume, point-to-point distance with
snapping to corners, one section plane, an exploded view and PNG screenshots.
The heavy features (compare, interference check, bill of materials, more
measurement types, notes, export, PDF and printing) stay in the desktop app.
Their rail icons are still there, dimmed, and open a panel that points to the
download.

- `index.html`, `viewer.css`: the page.
- `js/main.js`: everything the viewer does.
- `js/i18n.js`: the viewer's German and Slovenian text.
- `js/occt-worker.js`: reads STEP, IGES and BREP in the background.
- `package.json`, `package-lock.json`: the library versions.
- `vendor.sh`: copies the library files, the desktop app's icons and the
  sample model (`tests/data/assembly.step`) into `vendor/`, which is not kept
  in git.

To update a library, change its version in `package.json`, run
`npm install --prefix site/viewer` and commit the new `package-lock.json`.
