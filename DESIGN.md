---
version: alpha
name: Doc Anonymizer
description: "A desktop tool that redacts personal data from documents offline, plus its presentation site. Light only. The app is a quiet slate interface with one sky-blue primary; the site uses the two blues of the logo and its redaction ink on a cool light ground."

colors:
  app:
    ground: "oklch(98.4% .003 247.858)  # slate-50"
    surface: "#ffffff"
    text: "oklch(27.9% .041 260.031)  # slate-800"
    muted: "oklch(55.4% .046 257.417)  # slate-500"
    hairline: "oklch(92.9% .013 255.508)  # slate-200"
    primary: "#0284c7  # primary-600"
    primary-hover: "#0369a1  # primary-700"
    primary-soft: "#e0f2fe  # primary-100"
    danger: "oklch(57.7% .245 27.325)  # red-600"
    warning: "oklch(66.6% .179 58.318)  # amber-600"
    success: "oklch(59.6% .145 163.225)  # emerald-600"
  site:
    bg: "#f3f6f9"
    surface: "#e4ebf2"
    paper: "#ffffff"
    ink: "#0b1f33"
    muted: "#45576a"
    accent: "#0a72c2"
    accent-press: "#085c9e"
    sky: "#1f9bdb"
  logo:
    shield-left: "#0A72C2"
    shield-right: "#1F9BDB"
    redaction-bar: "#0B1F33"

typography:
  app:
    family: "system stack (-apple-system, Segoe UI, Roboto, Noto Sans)"
    sizes: "12, 14, 18, 20, 24, 30 px (--text-xs to --text-3xl); nothing below 12"
    weights: "500, 600 (tokens); 600 is the heaviest"
  site:
    family: "Work Sans, self-hosted in site/fonts/ (300, 400, 500)"
    body: "clamp(17px, 1rem + 0.25vw, 19px)"
    lead: "clamp(20px, 1.1rem + 0.7vw, 26px)"
    head: "clamp(36px, 1.3rem + 3.6vw, 72px)"

rounded:
  app: { radius-lg: 8px, radius-xl: 12px, radius-2xl: 16px, radius-3xl: 24px, radius-full: 9999px }
  site: { all: 4px }

spacing:
  app: "0.25rem steps (--space-1 to --space-20)"
  site:
    margin: "clamp(16px, 3vw, 44px)"
    gap: "clamp(16px, 2vw, 28px)"
    section: "clamp(96px, 12vw, 200px)"
    header: 68px
---

## Direction

- **Product:** a desktop app that removes personal data from Italian documents without anything leaving the computer.
- **Character:** calm and trustworthy, like a tool a lawyer or a clinic would hand a folder to.
- **World:** the redaction bar. The logo is a shield with three lines of text, the middle one blacked out.
- **Signature:** the dark redaction bar of the logo (`#0B1F33`, `--color-redaction` in the app).
    - Site: in the demos it slides over each piece of sample personal data (`.pii .t`).
    - App: the idle screen shows a small sheet with two lines blacked out (`.sheet`), the one rich moment of the screen. It stays still.

## Rules

- Two separate token files, because Netlify publishes only `site/` and the app's files are not reachable there:
    - app: `src/styles/tokens.css` (raw values only), `src/styles/global.css` (base and shared utilities);
    - site: `site/styles/tokens.css`, `site/styles/global.css`.
- Component styles sit next to their component (`src/App.css`). No Tailwind.
- Icons: Lucide, stroke 2 (`lucide-react` in the app, inline SVGs from lucide.dev in the site).
- Light theme only, in the app and on the site.
- Motion in the app: 0.15 s for hover and state changes, 0.3 s for panels (`--duration-fast`, `--duration-slow`). The site turns its motion off under `prefers-reduced-motion`.
- Sample documents in the site demos keep `lang="it"` and stay Italian on `/en/` too.
- App type weights: 400 to 600. Titles and percentages use `--weight-semibold`, small labels `--weight-medium`.
- App labels in sentence case, with no uppercase transform or wide tracking. The formats line keeps PDF, DOCX and TXT because they are acronyms.
- App panels (`.panel`) are solid white with a slate-200 hairline: no frosted glass, no glow on the progress bar.
- The app turns animations and transitions off under `prefers-reduced-motion` (`src/styles/global.css`).
- App chrome stays quiet:
    - icons in slate-500 at 16 or 20 px, never their own colour;
    - the sky-blue primary only on the main button, the percentages and the progress bar;
    - buttons without shadows; disabled at 50% opacity, a press scales to 0.98, a focus ring in primary-600;
    - one panel radius (`--radius-2xl`) for the folder cards and the status panel.
- Motion names its properties, never `transition: all`. The progress bar grows with `transform: scaleX`, not its width. Nothing loops except the spinner of a running task.
- App copy: sentence case, no exclamation marks, no full stop on titles, labels and single lines. Ongoing states end with "…" ("Processing documents…"); placeholders have none ("Choose a folder").
- The site demos copy the app's screen and its words: change them together (`site/index.html`, `site/en/index.html`, the list in `tests/site.test.mjs`).
- Why: the UI passes of 2026-12-18 (the noted gaps, then `unslop:unslop`) removed weight 700, uppercase labels, `.glass`, `--shadow-glow`, the pulsing icon, `transition: all` and the 10 px text, all on the shared list of AI-made defaults.
