---
paths:
  - "site/**"
  - "netlify/**"
  - "netlify.toml"
  - "scripts/site-en.mjs"
  - "public/**"
  - "tests/{contact,language,site,site-en}.test.mjs"
---

# Logo and landing page

- Logo source: `public/logo.svg` (dark variant `public/logo-dark.svg` for the README). Change the SVG, then regenerate the files made from it:
  - `public/icon.png`: 1024px, app and installer icon.
  - `site/logo.svg`: a copy for the landing page.
  - `site/email-logo.png`: 192px, transparent, the logo of the contact-form email.
- Icons: Lucide, stroke 2 (`lucide-react` in the app, SVGs copied inline from lucide.dev in `site/`).
- Landing page: plain files in `site/` (HTML, CSS, JS, self-hosted Work Sans in `site/fonts/`), deployed to Netlify from `netlify.toml` by the `deploy` job of `.github/workflows/site.yml`, after the tests passed on the pull request.
- Its copy is Italian at `/`, with an English page at `/en/` (same mechanism as Gittalo):
  - Every translatable element carries its English in `data-en` (inner HTML) or `data-en-<attribute>` (any attribute, e.g. `aria-label`, `alt`, `content`, `href`).
  - `site/en/index.html` and `site/en/404.html` are generated, never edited: `node scripts/site-en.mjs` (the Netlify build command) applies the English and translates the JSON-LD. It is gitignored, so run the script to preview `/en/` locally. JSON-LD text with no copy on the page goes in `LD_EN` in that script; the build fails on a missing one.
  - The IT/EN switch is a plain link between the two URLs, with hreflang in the `<head>` and in `site/sitemap.xml`. Asset paths stay root-absolute (`/styles/global.css`) so they load from `/en/` too. `tests/site-en.test.mjs` checks all of this.
  - `/` follows the browser language through `netlify/edge-functions/language.mjs` (rules in `docs/specifications.md`, section 8). `tests/language.test.mjs` checks it.
  - New copy needs its `data-en` too: `tests/site.test.mjs` fails on visible text without one. The Italian sample documents in the demos carry `lang="it"` and stay Italian.
- SEO/GEO files: `site/robots.txt`, `site/sitemap.xml` (update `lastmod` when the page changes), `site/llms.txt`, the JSON-LD in the `<head>` (its FAQPage mirrors the FAQ) and `site/og-image.jpg` (a 1200x630 screenshot of the hero).
- `site/og-image-en.jpg` is the same screenshot of `/en/`, taken at 1440x756 and scaled to 1200x630 so the English title stays on two lines. The `/en/` meta tags and JSON-LD `image` / `screenshot` point to it through `data-en-content`.
- The CSP in `netlify.toml` has no `'unsafe-inline'`: no inline `style` attributes, and the one inline script is allowed by its hash (recompute it if that line changes).
- The archive photos in `site/assets/` are CC BY-SA 4.0: the credit line in the footer must stay (sources in `site/assets/credits.json`).
- Contact form: a `<dialog>` in `site/index.html` posting to `netlify/functions/contact.mjs` (Resend, env vars in `.env.example`), ported from Gittalo. `@netlify/blobs` is a devDependency on purpose: Netlify bundles it into the function, and electron-builder leaves it out of the installers. Tests: `npm run test:site` (`npm run test:coverage` with the floor).
- Analytics: just-analytics, with the site UUID chosen in advance and set in `site/index.html` (`data-website-id`).
