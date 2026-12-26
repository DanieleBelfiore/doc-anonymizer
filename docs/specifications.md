# Specifications

How Doc Anonymizer must behave: the desktop app, its detection rules, the presentation site and the contact form.

## 1. How to use it

- **For a review:** compare the code with the section of its area, then try the cases in section 13, starting from the ones marked "by hand".
- **When code and specification disagree:** read the decisions (section 11) and the open points (section 12), then ask the owner which of the two is wrong. Never adapt the specification to the code in silence.
- **When a behaviour changes:** update this file in the same change.

What is elsewhere:

| What | Where |
|---|---|
| Commands, conventions, release process, traps in the prompt and in the code | `CLAUDE.md` and the rule of each area in `.claude/rules/` |
| Parts, flows, data, messages between the parts | `docs/architecture.html` |
| What to do when it breaks, secrets, accounts | `docs/runbook.md` |
| Look, and the style of the app copy | `DESIGN.md` |
| Full instructions given to the model | `PROMPT_TEMPLATE` in `engine/anonymizer.py` |
| Site copy, FAQ included | `site/index.html` |

## 2. Purpose, users and limits

The app removes personal data from a folder of Italian documents, so that they can be passed to a consultant, a colleague or another AI tool. The documents never leave the computer.

| User | Where | What they can do |
|---|---|---|
| Person with documents to clean | desktop app, no account | choose two folders, download the model, start, cancel, open the results |
| Visitor | site, no account | read, try the demo, download the installer, write to the owner |
| Owner | mailbox | receive the messages of the contact form |

There are no roles and no login.

What it does not do, on purpose:

- It does not send documents, their text or usage statistics anywhere.
- It does not change the original files.
- It does not support languages other than Italian (section 6).
- It has no detection modes to choose from (section 11).
- It does not need a graphics card. With the Ollama of the installers the model runs on the CPU on Windows and Linux, and also uses the graphics part of the Apple chip on macOS.
- It does not promise to find everything, and the result can vary a little between two runs on the same document. The site says so in its FAQ and asks to look over a sensitive document before sharing it.
- It does not read the pictures inside a DOCX. It says so on the final screen (section 5).

## 3. Common rules

- **Offline:** the engine calls the model only on `127.0.0.1:11434`. The app goes online for two things, neither about the documents:
  - the model download, once, when the user asks for it (section 4);
  - the check for a new version at startup (section 10).
- **Language:** the app interface is in English. The site is in Italian and English (section 8).
- **Formats:** `.pdf`, `.docx` and `.txt`, with the extension in upper or lower case.
- **Labels:** the labels that replace the data are in English and in square brackets (section 6).
- **Licence and price:** free, MIT licence.

## 4. Local AI engine

### Startup

- The app reuses an Ollama that already answers on `127.0.0.1:11434`. Otherwise it starts its own.
- It stops Ollama when the window closes or the app quits, only if it started it. A run in progress stops too.
  - An Ollama that does not close within 3 seconds is forced to.
- On macOS the app stays open without its window. Opening the window again starts the engine again.
- The window opens at once, without waiting for the engine.
- The default model is `gemma4:e2b`. The `OLLAMA_MODEL` variable changes it.

| State | When | What the user sees |
|---|---|---|
| Checking, starting | the engine does not answer yet | "Starting the local AI engine…" |
| Model missing | the engine answers, the model is not installed | the model name, "one-time download (~7.2GB)" and "Download AI model" |
| Downloading | after the click | status, percentage and progress bar |
| Ready | engine and model present | no message |
| Error | no answer after 30 attempts, or the download failed | the reason of the error and "Try again" |

- The app tries once per second, up to 30 attempts, then says "Local AI engine did not start. Is Ollama installed?".
- A failed download says "Model download failed: …" with the reason Ollama gives, as it writes it (disk full, no network, an Ollama too old for the model). If Ollama itself stops: "the local AI engine stopped".
- "Try again" starts the engine again and repeats the checks. After a failed download it goes back to "Download AI model".
- After a run that ends with an error the app checks the engine again, and starts it if it stopped.
- "Start" works only in the ready state.

### Calls to the model

- A long text goes to the model in parts of at most 6000 characters, cut at a white space. Each part repeats the last 300 characters of the one before, so a find on the cut is still read whole.
- Each answer has 180 seconds. A failed call or an unreadable answer is tried again twice, so three attempts in all.
- After the third failure the file is skipped with a warning (section 5).
- An answer with no list of finds is not "no personal data": the file is skipped with a warning.
- The model stays loaded for 30 minutes after a call, so a slow file does not force a reload.
- If the engine or the model is missing when the run starts, the whole run stops with one error instead of one warning per file.

Code: `electron/ollama.js`, `electron/main.js`, `engine/llm_client.py`, `engine/processor.py`, `src/App.tsx`.

## 5. Anonymizing a folder

### Before starting

- The user chooses "Source folder" and "Destination folder". Both are required.
- The two folders must be different, also when one is a link to the other. If they are the same: "Source and destination folders must be different."
- The destination folder is created when missing.
- One run at a time.

### During the run

- Files are read one at a time. Each copy keeps the name of the original.
- The screen shows "Processing documents…", a percentage and a progress bar. "Current file" is the file being read.
  - The percentage is how many files are finished over the total, skipped ones included.
- A file that cannot be read or processed (damaged, protected by a password) is skipped: no copy is written, the reason is kept and the run goes on.
  - When the destination holds a copy from an earlier run, it stays and the reason says so.
- "Cancel" stops the run without an error message and goes back to the first screen.
  - Copies already written stay in the destination folder.
  - The file in progress is not written. The same holds when a save fails, for example on a full disk.

### At the end

- The title of the screen says how it went. The system window has the same title.

| Result | Title | Buttons on the screen | System window |
|---|---|---|---|
| every file done | "Documents anonymized" | "Back", "Open folder" | "All documents have been processed.", with "Open Folder" and "Close" |
| some files skipped | "2 of 3 documents anonymized" | "Back", "Open folder" | how many were skipped, with "Open Folder" and "Close" |
| every file skipped | "No documents anonymized" | "Back" | how many were skipped, with "Close" |

- A file to check counts as done.
- Skipped files are listed with their reason, under "N files skipped".
- Files written but to be looked at are listed with the reason, under "N files to check". One file can have several reasons:
  - the model returned a text that was not removed, because it is not in the document as written or its type is not in the list of section 6;
  - pages were read from an image, where a letter can be misread (the pages are named);
  - a DOCX holds pictures, charts or embedded files, which are not checked.
- "Back" keeps the two folders chosen.

| Error | When |
|---|---|
| "Input folder not found: …" | the source folder no longer exists |
| "No supported files found" | the source folder holds no PDF, DOCX or TXT file |
| "AI engine not reachable at …" | Ollama does not answer |
| "AI model '…' not installed. …" | the model is missing |

An error brings the user back to the first screen, with the folders still chosen. No system window opens.

Code: `src/App.tsx`, `electron/main.js`, `electron/engine-run.js`, `engine/processor.py`.

## 6. What is personal data

### Types and labels

| Type | What it covers | Label |
|---|---|---|
| `PERSON` | names of real people, health and professional staff included, also in capitals | `[NAME]` |
| `ADDRESS` | full addresses: via, viale, piazza or corso with name and number | `[ADDRESS]` |
| `PHONE` | phone numbers | `[PHONE]` |
| `EMAIL` | email addresses | `[EMAIL]` |
| `FISCAL_ID` | codice fiscale and partita IVA | `[FISCAL_ID]` |
| `ORG` | specific private organizations: law firms, companies | `[ORG]` |
| `DATE_OF_BIRTH` | the date of birth only | `[DATE_OF_BIRTH]` |
| `IBAN` | IBAN and bank account numbers | `[IBAN]` |
| `ID_DOCUMENT` | identity card and passport numbers | `[ID_DOCUMENT]` |
| `LICENSE_PLATE` | Italian vehicle plates | `[LICENSE_PLATE]` |

### What stays in the document

- Titles and roles (Dr., Avv., Sig., "medico curante"): only the name next to them is removed.
- Generic departments (Cardiologia, Amministrazione) and cities on their own.
- Clinical acronyms, values with their unit, technical codes, case numbers, field labels, "IVA" as a tax.
- Dates other than the date of birth: report, request, sampling, check-in, issue, signature.

A person's name inside a street name belongs to the address, not to the person.

### Who decides

- The local model decides, reading the context. There are no generic rules for names and companies.
- Every occurrence of a text the model returns is removed in the whole document, the other pages of a PDF included.
- Not preventing the match: capitals or lower case, more or fewer spaces, an underscore, a line break or a hyphenation inside a name, invisible characters, a straight or curly apostrophe.
- Phone numbers, tax codes, IBANs, document numbers and plates match with or without spaces, dots, dashes, slashes and brackets. Phone numbers also with or without the prefix 39.
- Only whole words are removed: "Anna" stays inside "Annamaria". Words glued together ("Nome:RossiVia") count as separate. When the text is never there as a whole word, it is removed wherever it is.
- A name or a company of one word is not removed where it is all in lower case: it can be a common word ("Costa", "costa").
- When two finds overlap, even in part, all the text they cover is removed. The label is that of the longest. At equal length a safety net wins over the model.

### Safety nets

Four fixed checks run on every text next to the model:

| Data | Rule | Why |
|---|---|---|
| Codice fiscale | any text in the standard 16-character format, upper or lower case, with no label needed, also in groups or glued to a word. Also with letters in place of digits, as issued for duplicates | the model misses it now and then, and the format is fixed |
| IBAN | Italian and San Marino format, with or without spaces and dashes | the format is fixed |
| Email | any email address | the format is fixed |
| Date of birth | any date within 60 characters before or after "Data di nascita", "Data nascita", "Data e luogo di nascita", "Nascita:", "nato il", "nata il", "nato/a il", "nato l'" or "n. il", plurals included. The first date within 80 characters after "nato a", "nata a" or "nato in" | with many dates in one document the model picked the wrong one, every time |

- A date is day, month, year or year, month, day with `/`, `-` or `.`, or has the month in words, in full or shortened ("12 marzo 1980", "1° mar. 1980").
- The label can come before or after its date, because the text taken from a PDF does not keep the visual order.
- The check on dates may remove another date close to the label. This is accepted: removing one date too many costs much less than leaving personal data.
- A new safety net is allowed only for data with a fixed format or a reliable label nearby. Never for names or organizations.

### Italian only

- The instructions to the model, the safety nets (except the one for emails), the address rules and the OCR are made for Italian documents.
- On other languages the results are not tested and are expected to be worse. The README and the site say so.

Code: `engine/anonymizer.py`.

## 7. The anonymized copy

| Format | How the data is removed |
|---|---|
| TXT | the label takes the place of the data |
| DOCX | the label takes the place of the data, everywhere there is text |
| PDF with text | a black box covers the data, and the text under it is removed from the file |
| Scanned PDF | a black box covers the words, and the image under it is erased |

- **DOCX:**
  - The document is analysed as a whole, not one paragraph at a time: on very short texts the model found nothing.
  - Read and cleaned: body, tables (nested ones and merged cells too), headers, footers, footnotes, endnotes, comments, text boxes, equations, links, form controls, bookmark names, texts of numbered lists, names of the styles made by the user and the alternative texts of pictures.
  - Text deleted with "Track changes" is removed for good. The names of who changed or commented become "Author".
  - Author, title and the other properties are emptied, and so are the data linked to the document (custom XML).
  - A link that leads to personal data, such as an email address or a profile with the name in it, no longer leads anywhere.
  - The link to a mailing list (mail merge) is removed: the document stays, without its list of recipients.
  - The preview picture of the first page and the hidden copy of a date chosen in a form are removed.
  - The label keeps the formatting of the first piece of text it replaces.
  - Data split across two paragraphs is removed from both.
  - A document with no text is still copied, with its properties emptied.
- **PDF:**
  - Each page is analysed on its own, then what was found on any page is removed from all of them.
  - A page is also read with OCR in Italian when it has fewer than 10 characters of text, when pictures cover at least a tenth of it, or when a font does not say which letters it draws: the name is on the page, but its text is nonsense.
  - When the reading is poor (confidence under 75 out of 100) the page is read again upside down, and the better reading is used.
  - Form fields and written notes become plain page content, and are cleaned like the rest. The form can no longer be filled in. Pop-up notes are removed.
  - What is in the file but not on screen is cleaned too: the area outside a cropped page, hidden layers. It stays hidden in the copy.
  - Properties, attachments, scripts and the private data of the program that made the file are removed. Bookmarks, page labels and every other text inside the objects of the file (layer names, destinations, descriptions for screen readers) are cleaned. The texts that go with the drawn ones (to copy, to describe, to spell out) are removed.
  - JPEG pictures lose author, description and place of the shot. The picture itself does not change.
  - Links that hold personal data are removed, and so are the ones under a black box. The others stay.
- **TXT:** always written as UTF-8.
  - Read as UTF-8, or as UTF-16 or UTF-32 when the file says so. UTF-16 without its mark is skipped with a warning.
  - A file that is not UTF-8 is read with the encoding of old Windows files (cp1252).
  - A UTF-8 file with a few damaged bytes stays UTF-8: only those bytes become "�". It counts as damaged when its good accented letters are at least as many as the wrong bytes, so a file with very few accents can be taken for a Windows one.

Code: `engine/processor.py`.

## 8. Site

### Languages

- Italian at `/`, English at `/en/`. The IT/EN switch is a link between the two.
- `/` follows the browser language:

| Request to `/` | Result |
|---|---|
| Italian is the first supported language | stays on `/` |
| Region is Italy (`en-IT`, `de-IT`) | counts as Italian |
| English is the first supported language | `/en/` |
| No supported language | `/en/` |
| No language header (crawlers) | stays on `/` |
| Click on the IT/EN switch, or any link of the site itself | stays on `/`: the choice wins over the browser |

- The redirect is temporary (302), keeps the query string and applies only to page loads.
- Every visible text exists in both languages. The sample documents stay in Italian on `/en/` too.
- An unknown address shows a "page not found" page in the language of its path, kept out of search engines.

### Content

- "Scarica" ("Download") leads to the latest release on GitHub.
- The page works without JavaScript for reading and for the contact form.
- With reduced motion set, the demo does not switch between original and anonymized on its own.
- The credit of the archive photos stays in the footer: their licence (CC BY-SA 4.0) requires it.
- Visits are counted by just-analytics, only on the real domain, not on previews or local runs. The desktop app sends no statistics.

Code: `site/index.html`, `site/main.js`, `site/404.html`, `scripts/site-en.mjs`, `netlify/edge-functions/language.mjs`, `netlify.toml`.

## 9. Contact form

| Field | Rule |
|---|---|
| Name | required, up to 100 characters |
| Email | required, valid format, up to 254 characters |
| Message | required, up to 3000 characters |

- The message reaches the owner by email. A reply goes to the sender.
- The site does not save the message and writes no log. It stores only the date and the count of the day's messages.
- What the sender writes cannot change the layout or the subject line of the email.

| Case | Answer | Text |
|---|---|---|
| Sent | 200 | "Messaggio inviato. Ti rispondo appena posso." |
| Field missing, too long or not valid | 400 | "Controlla nome, email e messaggio, poi riprova." |
| Too many messages | 429 | "Troppi messaggi: riprova più tardi." |
| Missing configuration, or the count is unavailable | 500 | "Invio non riuscito: riprova più tardi." |
| The email service refuses | 502 | "Invio non riuscito: riprova più tardi." |

- **Limits:** 3 requests in 10 minutes from the same IP address (a refused one does not count), and 30 messages a day in all. The day changes at midnight UTC.
  - The daily limit exists because the email account also serves other sites.
  - The limit per address lives in memory and may start again earlier. This is accepted for a contact form.
  - A message with a wrong field counts for the address, not for the day.
  - A message that the email service refuses counts for the day too. This is accepted.
  - If the daily count cannot be read, nothing is sent.
- **Bots:** whoever fills the hidden field gets a fake confirmation and nothing is sent.
- **Test mode:** a request with the secret test token goes to a test address of the email service, never to the owner. It counts for both limits.
- With JavaScript the answer appears in the form, in the language of the page, and the fields are emptied after a successful send. Without it, a page with the answer and a link to the site opens, in the same language.

Code: `netlify/functions/contact.mjs`, `site/main.js`, `site/index.html`.

## 10. Installers and new versions

- Installers: `.dmg` for macOS, `.exe` for Windows, `.AppImage` for Linux. They include the engine, the OCR and Ollama, not the model.

| System | Version | Processor | Why |
|---|---|---|---|
| macOS | 14 or later | Apple Silicon | Ollama asks for 14, the installer is built for Apple Silicon only |
| Windows | 10 22H2, or 11 | Intel or AMD, 64 bit | Ollama asks for 22H2, the installer carries its Intel and AMD version |
| Linux | as recent as Ubuntu 26.04 | Intel or AMD, 64 bit | the engine is built on that system and needs its libraries, or newer ones |

- Memory: 8 GB, 16 recommended. Disk: about 10 GB free.
- At startup the app asks GitHub for the latest release. If it is newer: "New version available: v…", a link to the download page.
- The app never updates itself. If the check fails, the user sees nothing.
- The current version is always in the footer.

When a release is published and how its number is chosen are in `.claude/rules/release.md`.

Code: `src/App.tsx`, `package.json`, `.github/workflows/release.yml`.

## 11. Decisions

The date is the one of the commit that brought the decision in. All were taken by the owner.

| Date | Decision | Reason |
|---|---|---|
| 2026-07-15 | A local model replaces the rule-based detection | it understands the context, such as a person's name against a street with the same name |
| 2026-07-15 | One detection mode, no "default" and "aggressive" | the model handles the context the old modes tried to cover |
| 2026-07-15 | Two safety nets, codice fiscale and date of birth | the model misses the first at times, and picked the wrong date on documents with many dates |
| 2026-07-15 | Better one date too many than one personal datum left | the cost of a miss is much higher |
| 2026-07-15 | Italian documents only, for now | instructions, checks and formats are Italian; another language needs its own, plus its own test documents |
| 2026-07-15 | CPU only on Windows and Linux, without the GPU components | they were most of the size of the package |
| 2026-11-03 | A daily limit on the contact form, besides the one per address | a flood must not use up the email quota shared with other sites |
| 2026-11-03 | English at its own address `/en/`, not swapped in the page | each address shows its own language, also to search engines |
| 2026-11-03 | `/` follows the browser language | not recorded |
| 2026-11-03 | An Italian region counts as Italian | people living in Italy with the system in English read the Italian page |
| 2026-12-22 | Close every gap found that left personal data readable | the copies are meant to be shared: what stays hidden in the file is shared too |
| 2026-12-22 | Safety nets for IBAN and email too | the format is fixed |
| 2026-12-22 | On macOS Ollama stays complete and uses the graphics part of the chip | it was already so in the installers, only the texts said CPU everywhere |
| 2026-12-22 | A message refused by the email service still uses up the daily limit | not recorded |
| not recorded | App interface in English only | not recorded |
| not recorded | English labels in the anonymized documents | not recorded |

## 12. Open points

All to be answered by the owner. "Tried" means reproduced on 2026-12-22 with a simulated model. "Read" means seen in the code only. A number is never used again: the missing ones (1-10, 12-16, 18-21, 24, 26, 28, 32 and 33) were solved on 2026-12-22.

On 2026-12-22 the owner put off the points that need a choice, and the trials before the release (real model, installers on the supported systems), until they are needed. Do not list them again as left to do.

### Personal data that can stay visible

11. **File names.** A copy keeps the original name, even when it holds a person's name. Proposal: say it on the final screen; renaming is a separate choice.
34. **Pictures inside a DOCX.** A scan pasted in a Word document is not read, the app only says so. Proposal: read them with the OCR, as in PDFs.
35. **Length of the parts, on the real model.** 6000 characters per part comes from an estimate of the tokens, and was not tried with `gemma4:e2b`. Proposal: run `scripts/verify_test_corpus.py` and one long document before the release.

37. **Small pictures in a PDF.** On a page with text, pictures that cover less than a tenth of it are not read: a scanned signature strip stays, without a notice (tried). Reading every logo would slow down each page. Proposal: add a notice, without reading them.

40. **Text drawn as lines in a PDF.** Some graphics programs turn letters into shapes. On a page with other text they are not read, and stay without a notice (tried on 2026-12-23). It was so before 2026-12-22 too. Proposal: read with the OCR the pages with many shapes, after measuring how much slower it gets.

### Too much text removed

36. **PDF with tight or slanted lines.** The black box is as tall as the line of text. Where lines are very close, or written at an angle, it also erases a few letters nearby (tried). The same happens to visible text drawn over a hidden layer with personal data (tried). It was so before 2026-12-22 too. Proposal: use boxes as tall as the letters, after a check on real documents.

### Messages and behaviour of the app

17. **No invitation to check the result.** The site asks to look over a sensitive document, the app does not. Proposal: one line on the final screen.
22. **Files left out in silence.** Subfolders and other formats are ignored without a word, while the site says "Whole folders". Proposal: say how many were left out; subfolders are a separate choice.
23. **Copies overwritten.** Files with the same name in the destination are replaced without asking (read). Proposal: warn when the folder is not empty.
25. **Technical messages.** Reasons and errors appear as the program writes them (read). Proposal: plain sentences for the common cases.
27. **Interface in English.** The app is for Italian documents and its screens are only in English. Proposal: Italian and English, following the system.

### Site and documents

38. **Installers built on the newest systems.** `release.yml` asks for the "latest" machines, which today are macOS 26 and Ubuntu 26.04 (seen in the build log of version 1.6.3).
    - Linux: older distributions are left out, and the limit moves up by itself when GitHub changes the machine.
    - macOS 14 and 15: the OCR in the installer comes from macOS 26 and may not start there. Not tried.
    - Proposal: build on fixed, older machines, and lower the Linux requirement after a test.
39. **Intel Macs.** There is no installer for them. Proposal: leave it so, unless somebody asks.
29. **Unsigned installers.** The build signs neither the macOS nor the Windows one (seen in the build log of version 1.6.3), so both systems may block the first opening. README and site do not say it. Not tried. Proposal: explain how to open it, or sign it.
30. **Demos that differ from the app.** `DESIGN.md` asks the demos to copy the app screen.
    - The site shows a choice of categories, a list of found files, "5 of 5 documents anonymized" and "local engine ready". The app has none of them.
    - The site and `site/llms.txt` say that every find is replaced by its label. In PDFs it is a black box.
    - Proposal: align the demos and the texts to the app.
31. **No privacy notice.** The form collects name, email and message and passes them to an email service. The site has no privacy page. Proposal: add it, linked from the form and the footer.

## 13. Cases to try

`verify_test_corpus.py` is in `scripts/`. It needs Ollama with the model and a run of the engine on `test_input/`, so it is not part of the CI. The other tests simulate the model.

### Detection

| Case | Expected result | Test |
|---|---|---|
| Empty text | the model is not called | `tests/engine/test_anonymizer.py` |
| Name twice, once with more spaces | both removed | `tests/engine/test_anonymizer.py` |
| Codice fiscale in lower case, returned by the model as an address | `FISCAL_ID` | `tests/engine/test_anonymizer.py` |
| Date before or after its label | date of birth found | `tests/engine/test_anonymizer.py` |
| Two finds that overlap in part | all removed, with the label of the longest | `tests/engine/test_anonymizer.py` |
| Type not in the list | not removed, listed as "to check" | `tests/engine/test_anonymizer.py` |
| Answer without the list of finds | error, never a clean copy | `tests/engine/test_anonymizer.py` |
| Same name in capitals, in lower case, with a curly apostrophe | removed | `tests/engine/test_anonymizer.py` |
| "Costa" as a name, "costa" as a verb | only the first removed | `tests/engine/test_anonymizer.py` |
| "Anna" next to "Annamaria" | only the first removed | `tests/engine/test_anonymizer.py` |
| IBAN or phone with other spaces than the find | removed | `tests/engine/test_anonymizer.py` |
| "nato a … il …", "nato l'8 marzo", month in words, year first | date of birth found | `tests/engine/test_anonymizer.py` |
| "terminato il", "consegnato il" with a date | the date stays | `tests/engine/test_anonymizer.py` |
| Name hyphenated at the end of a line, or with invisible characters | removed | `tests/engine/test_anonymizer.py` |
| Codice fiscale with letters for digits, IBAN, email, all missed by the model | removed | `tests/engine/test_anonymizer.py` |
| Name on the cut between two parts of a long text | removed | `tests/engine/test_anonymizer.py` |
| Long document on the real model | names at the end removed too | by hand |
| Clinical acronyms, "IVA 22%", department, case number | all stay | `scripts/verify_test_corpus.py` (05) |
| Cities on their own | stay | `scripts/verify_test_corpus.py` (12) |
| Person and street with the same name | both removed | `scripts/verify_test_corpus.py` (11) |
| Patient and health staff | all names removed | `scripts/verify_test_corpus.py` (13) |
| Another date far from the label of the date of birth | stays | by hand |

### Files

| Case | Expected result | Test |
|---|---|---|
| TXT with a name | `[NAME]` in its place | `tests/engine/test_processor.py` |
| DOCX, name in several pieces and in a table | removed, formatting kept | `tests/engine/test_processor.py` |
| DOCX, name across two paragraphs | removed from both | `scripts/verify_test_corpus.py` (docx_05) |
| DOCX with no text | copied | `tests/engine/test_processor.py` |
| DOCX, name in header, footer, nested table, footnote, comment, text box, link, form control, equation, properties | removed from the whole file | `tests/engine/test_processor.py` |
| DOCX, merged cells | the text around the name stays | `tests/engine/test_processor.py` |
| DOCX with a picture | listed as "to check" | `tests/engine/test_processor.py` |
| PDF, name in properties, notes, fields, bookmarks, links, attachments, hidden layers, page labels, screen reader texts, texts nested in other objects | removed from the whole file | `tests/engine/test_processor.py` |
| PDF, name found on one page only | removed from the others too | `tests/engine/test_processor.py` |
| DOCX, a find that is also a page measure or a font name | layout and styles do not change | `tests/engine/test_processor.py` |
| PDF, link on a removed text next to another link | the other link stays | `tests/engine/test_processor.py` |
| PDF, page boxes with unusual values | done, same page size | `tests/engine/test_processor.py` |
| PDF, rotated or cropped page | removed, the other words stay | `tests/engine/test_processor.py` |
| TXT in UTF-16 | cleaned with its mark, skipped without | `tests/engine/test_processor.py` |
| TXT in UTF-32 with its mark | cleaned | `tests/engine/test_processor.py` |
| DOCX, name in a numbered list, a style, a smart tag, a form field | removed from the whole file | `tests/engine/test_processor.py` |
| PDF with a font that does not say its letters | read with OCR | `tests/engine/test_processor.py` |
| PDF, name in layer settings, destinations, notes of a JPEG | removed from the whole file | `tests/engine/test_processor.py` |
| Save that stops halfway | no broken copy, the earlier one stays | `tests/engine/test_processor.py` |
| TXT of old Windows, or UTF-8 with a damaged byte | accented letters kept | `tests/engine/test_processor.py` |
| Good and damaged files in a row | each one is announced before it is read, the percentage counts both | `tests/engine/test_processor.py` |
| Scan upside down | read again turned, boxes on the right words | `tests/engine/test_processor.py` |
| Scan with a stamp, stored in strips, or cropped | OCR runs on the whole page | `tests/engine/test_processor.py` |
| Find that is not in the document | copy written, listed as "to check" | `tests/engine/test_processor.py` |
| PDF with text | the name is no longer in the file, the rest is | `tests/engine/test_processor.py` |
| Page with no text | OCR, one box per word | `tests/engine/test_processor.py` |
| Italian OCR in the installers | each build reads `image.png` with the Italian files | `.github/workflows/release.yml` |
| Real scan in Italian | name and codice fiscale covered | by hand, on each system |
| PDF with a password | skipped, no copy | `scripts/verify_test_corpus.py` (23) |
| Damaged file among good ones | warning, the others are done | `tests/engine/test_processor.py` |
| Other format in the folder | no copy | `tests/engine/test_processor.py` |
| Missing folder, or no supported file | the error of section 5 | `tests/engine/test_processor.py` |

`verify_test_corpus.py` cannot see the covered image of case 18: it reads only the text of the file, and a scan has none.

### Engine and app

| Case | Expected result | Test |
|---|---|---|
| Unreadable answer, then a good one | the second is used | `tests/engine/test_llm_client.py` |
| Every attempt fails | error with the number of attempts | `tests/engine/test_llm_client.py` |
| Model not installed | clear error | `tests/engine/test_llm_client.py` |
| Network off, model already downloaded | the run works | by hand |
| First launch without the model | download offered, then "Start" works | by hand |
| Ollama already running | reused, still running after closing the app | `tests/ollama.test.mjs` |
| Engine that does not start, then a new try | it starts | `tests/ollama.test.mjs` |
| Model download that fails at once, halfway, or because Ollama stops | the reason in the error | `tests/ollama.test.mjs` |
| "Try again" pressed during a start that never answers | a new start | `tests/ollama.test.mjs` |
| Window closed while the engine is about to start | nothing starts | `tests/ollama.test.mjs` |
| Ollama that ignores the request to close | forced to, a new one starts | `tests/ollama.test.mjs` |
| Window closed and opened again at once | the old Ollama ends, a new one starts | `tests/ollama.test.mjs` |
| "Try again" after a failed start or download | engine ready, or the download offer | by hand |
| macOS, quit from the menu during a run | engine and Ollama stop | by hand |
| Same folder twice | error, no run | by hand |
| Same folder through a link | error, originals untouched | `tests/engine/test_processor.py` |
| "Cancel" halfway | finished copies stay, no error, the engine has stopped | by hand, on Windows too |
| Every file done, some skipped, all skipped | the title of section 5 | `tests/engine-run.test.mjs` |
| Error of the engine, crash, cancel | an error, never a success | `tests/engine-run.test.mjs` |
| Message of the engine cut in two pieces | read whole | `tests/engine-run.test.mjs` |
| Newer release on GitHub | link in the footer | by hand |

### Site and form

| Case | Expected result | Test |
|---|---|---|
| Every row of the language table (section 8) | as in the table | `tests/language.test.mjs` |
| Query string on `/` | kept in the redirect | `tests/language.test.mjs` |
| Visible text without English | the test fails | `tests/site.test.mjs` |
| Requirements different between site, `site/llms.txt` and README | the test fails | `tests/site.test.mjs` |
| Italian left on `/en/` | the test fails | `tests/site-en.test.mjs` |
| 404 page | English version, kept out of search engines | `tests/site-en.test.mjs` |
| Valid message | email to the owner, reply to the sender | `tests/contact.test.mjs` |
| Wrong email, missing name or message, name or message too long | 400, nothing sent | `tests/contact.test.mjs` |
| HTML in the message, line break in the name | no effect on the email | `tests/contact.test.mjs` |
| Hidden field filled | 200, nothing sent | `tests/contact.test.mjs` |
| Fourth message in 10 minutes | 429, another address gets through | `tests/contact.test.mjs` |
| Message 31 of the day | 429 until the next day | `tests/contact.test.mjs` |
| Count unavailable | 500, nothing sent | `tests/contact.test.mjs` |
| Test token right, wrong or missing | test address, or the owner | `tests/contact.test.mjs` |
| Attempts while blocked | the wait stays 10 minutes | `tests/contact.test.mjs` |
| Form without JavaScript | page with a link to the site, in the language of the page | `tests/contact.test.mjs` |
| Form on the real site after a deploy | 200 in test mode | `.github/workflows/site.yml` |
