<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="public/logo-dark.svg">
    <img src="public/logo.svg" alt="Doc Anonymizer logo" width="120">
  </picture>
</p>

# Doc Anonymizer

![image](image.png)

**Doc Anonymizer** is a professional, local-first desktop application designed to automatically redact sensitive information from documents while preserving their structure and clinical/technical utility. 

Built with privacy in mind, all processing happens **100% offline** on your machine. Your documents never leave your computer. (The app only goes online for two optional, document-unrelated tasks: the one-time AI model download and a version check against GitHub Releases at startup.)

![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Tech](https://img.shields.io/badge/tech-React%20%7C%20Electron%20%7C%20Python-green)
[![Latest Release](https://img.shields.io/github/v/release/DanieleBelfiore/doc-anonymizer?label=Latest%20Version)](https://github.com/DanieleBelfiore/doc-anonymizer/releases)

## 📥 Quick Download (For End Users)

> [!IMPORTANT]
> **Current Language Support**: This application is currently optimized and configured exclusively for **Italian** documents. PII detection (names, addresses, phone numbers, emails, codice fiscale / partita IVA, organizations, dates of birth, IBANs, ID document numbers, license plates) is tuned for the Italian language and legal formats.

You **do not need to be a developer** to use this application. You can download the ready-to-use installer for your specific operating system:

1.  Go to the [**Releases Page**](https://github.com/DanieleBelfiore/doc-anonymizer/releases).
2.  Download the package for your system:
    -   🪟 **Windows**: `.exe` installer (standard setup).
    -   🍎 **macOS**: `.dmg` package (drag to Applications), for Macs with Apple Silicon.
    -   🐧 **Linux**: `.AppImage` (portable executable, for recent distributions).
3.  Install and run. **No other setup (Node or Python) is required.**

---

## 💻 System Requirements

| | Minimum | Notes |
|---|---|---|
| **OS** | Windows 10 (22H2) or 11, macOS 14+, or a recent Linux (Ubuntu 26.04 or as new) | Set by Ollama on Windows and macOS, by the build system on Linux |
| **RAM** | 8 GB | 16 GB recommended for comfortable multitasking while the AI model runs |
| **Disk space** | ~10 GB free | ~200-300 MB for the app itself + ~7.2 GB one-time AI model download |
| **CPU** | Apple Silicon on macOS, 64-bit Intel or AMD on Windows and Linux | Intel Macs are not supported. No graphics card required: the model runs on the CPU on Windows and Linux, and also uses the graphics part of the Apple chip on macOS |
| **Internet** | Only for first-run setup | One-time AI model download (~7.2 GB) and an optional startup version check. Document processing itself never touches the network |

Processing speed depends on your computer: expect roughly a few seconds per page on a modern machine.

---

## ✨ Key Features

- **Multi-Format Support**: Anonymize `.pdf` (both native and scanned), `.docx`, and `.txt` files.
- **Deep OCR Integration**: Uses Tesseract OCR to "read" and redact scanned PDFs.
- **Local AI Detection**: Powered by a local LLM (via [Ollama](https://ollama.com), default model `gemma4:e2b`) that understands context — e.g. telling a person's name apart from a street named after them — instead of relying on fixed grammar rules.
- **Detects**: names, physical addresses, phone numbers, emails, codice fiscale / partita IVA, organizations, date of birth, IBAN, ID document numbers, and vehicle plates.
- **100% Privacy**: No cloud APIs, no internet required at processing time. The AI model runs entirely on your machine; the only network requests are the one-time model download on first launch and a version check against GitHub Releases at startup.

---

## 🏗️ Architecture

The app uses a hybrid architecture to ensure cross-platform compatibility:
1.  **Frontend**: React 19 + plain CSS with custom properties.
2.  **Shell**: Electron 45 — also manages a local **Ollama** sidecar process for AI inference.
3.  **Engine**: A Python 3 sidecar process that extracts text from documents and calls the local AI model to find sensitive data.

Pieces, flows and data in detail: [docs/architecture.html](docs/architecture.html). How it must behave: [docs/specifications.md](docs/specifications.md). Visual rules: [DESIGN.md](DESIGN.md).

---

## 👩‍💻 For Developers (Building from source)

If you want to contribute or build the app yourself, follow these steps:

### Prerequisites
- **Node.js** (v24+)
- **Python** (v3.14+)
- **Tesseract OCR**: Required for scanned document support.
- **[Ollama](https://ollama.com)**: Required for local AI detection.

### Setup
1.  **Clone & Install Node deps**:
    ```bash
    git clone https://github.com/DanieleBelfiore/doc-anonymizer.git
    cd doc-anonymizer
    npm install
    ```
2.  **Setup Python Engine**:
    ```bash
    cd engine
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    cd ..
    ```
3.  **Pull the AI model** (one-time, ~7GB):
    ```bash
    ollama pull gemma4:e2b
    ```
4.  **Run Development Mode**:
    ```bash
    npm run dev
    ```
    The app spawns `ollama serve` automatically if it's not already running.

### Checks
- `npm run typecheck`: TypeScript, `tsc --noEmit`.
- `npm run test:coverage`: site tests with the coverage floor (lines 90%, branches 85%, functions 80%).
- Engine tests, from the repo root with the venv active and `engine/requirements-dev.txt` installed:
    ```bash
    python -W "ignore:builtin type:DeprecationWarning" -m pytest tests/engine --cov=engine --cov-branch --cov-fail-under=90
    ```
- CI runs all three before building the installers.

### Landing page
- Plain files in `site/`, deployed to Netlify (`netlify.toml`) by the `deploy` job of `.github/workflows/site.yml`, after the tests. Rollback: Actions → Rollback → Run workflow (empty = the previous production deploy).
- The only build step is `node scripts/site-en.mjs`, which generates `site/en/index.html` and `site/en/404.html` from their Italian pages in `site/`.
- Preview it locally:
    ```bash
    python3 -m http.server 4321 --directory site
    ```
- Italian at `/`, English at `/en/`, linked by the IT/EN switch in the header.
- The English page is generated at build time from the `data-en` attributes of `site/index.html`.
- "Contatti" opens a form that posts to `netlify/functions/contact.mjs`, which mails the message with Resend.
- Limits: 3 messages per IP in 10 minutes (in memory) and 30 per day overall (a counter in Netlify Blobs, no personal data).
- Netlify env vars: `RESEND_API_KEY`, `CONTACT_TO`, `CONTACT_FROM` (see `.env.example`).
- Tests: `npm run test:site` (`npm run test:coverage` with the coverage floor).

## 📄 License

Distributed under the MIT License. See `LICENSE` for more information.

***

**Created with ❤️ for Privacy.**
