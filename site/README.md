# Oko3D website

The page at https://oko3d.com. It is plain HTML and CSS, no build tools.

- `index.html`, `style.css`: the page.
- `CNAME`: the custom domain.
- Screenshots, logo and font are not stored here. The workflow
  `.github/workflows/pages.yml` copies them from `docs/images/` and `assets/`
  when it publishes, so a new screenshot in `docs/images/` updates the site too.

To look at it on your computer, run from the repository folder:

    mkdir -p _site/img _site/fonts && cp -r site/. _site/ && cp docs/images/*.png assets/icon/oko3d.png _site/img/ && cp assets/fonts/Inter-*.ttf _site/fonts/
    python -m http.server -d _site

and open http://localhost:8000.
