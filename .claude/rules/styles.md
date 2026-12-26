---
paths:
  - "src/**/*.css"
  - "src/*.tsx"
  - "site/styles/**"
  - "site/*.html"
  - "DESIGN.md"
---

# Styles

- No Tailwind: plain CSS with custom properties.
- App (`src/`):
  - `src/styles/tokens.css`: custom properties only (colours, spacing, radii, type scale, shadows, motion).
  - `src/styles/global.css`: reset, base elements, shared utilities (`.panel`, `.btn-primary`, `.btn-secondary`, `.btn-icon`, `.spin`).
  - Both imported once by `src/main.tsx`, before `App`, so component CSS wins ties.
  - Component styles: a `.css` next to each component, imported by it (`src/App.css`).
- Site (`site/`): `site/styles/tokens.css` plus `site/styles/global.css` (fonts, base, page blocks, reduced motion), linked root-absolute from `site/index.html`.
- App and site keep separate tokens: different palettes and fonts, and Netlify publishes only `site/`, so the app's files are not reachable there.
