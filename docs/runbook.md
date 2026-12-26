# Runbook

What to do when Doc Anonymizer breaks. How it is built: [architecture.html](architecture.html). How it must behave: [specifications.md](specifications.md).

Two separate things can break: the **app** on the users' computers, which nobody can reach from here, and the **site** with its form.
Commands run from any folder, unless they say "repo root" (the folder of this repository). The `gh` ones need the GitHub CLI signed in as the owner.

## 1. First five minutes
1. Open <https://doc-anonymizer.danielebelfiore.dev>, then <https://doc-anonymizer.netlify.app>. Only the second opens: [Domain](#8-domain-dns-or-certificate). Neither: [Site down](#6-site-down-or-broken).
2. Look at the last builds and deploys:
   - `gh run list -R DanieleBelfiore/doc-anonymizer -L 10`
3. Look at the version offered to users, in the [releases](https://github.com/DanieleBelfiore/doc-anonymizer/releases), and at the providers: [Netlify](https://www.netlifystatus.com), [GitHub](https://www.githubstatus.com), [Resend](https://resend-status.com), [Cloudflare](https://www.cloudflarestatus.com). For the model: does <https://ollama.com/library/gemma4> open?

| Logs of | Where |
|---|---|
| Builds, releases, site deploys | [GitHub → Actions](https://github.com/DanieleBelfiore/doc-anonymizer/actions) |
| Contact form | [Netlify](https://app.netlify.com/projects/doc-anonymizer) → Logs → Functions → `contact`. Our code writes nothing: only crashes show |
| Emails of the form | [Resend → Emails](https://resend.com/emails) |
| App and engine | nowhere on disk: start the app from the Terminal to see them ([section 4](#4-the-local-ai-does-not-work)) |

## 2. Symptoms
| What the user sees | Section |
|---|---|
| A name or a number is still readable in the copy | [3](#3-personal-data-left-in-a-document) |
| "Local AI engine did not start. Is Ollama installed?", "Model download failed: …", "AI engine not reachable", "LLM call failed" | [4](#4-the-local-ai-does-not-work) |
| The system refuses to open the app, the new version does not open, every file or every scan is skipped, "Python process exited with code …" | [5](#5-broken-release-or-installer) |
| "Scarica" leads to an error or to no installer, no new version after a merge | [5](#5-broken-release-or-installer) |
| The site does not open, looks broken, `/en/` is missing | [6](#6-site-down-or-broken) |
| "Invio non riuscito", "Troppi messaggi", or the message never arrives | [7](#7-contact-form) |
| Certificate warning, or the domain leads elsewhere | [8](#8-domain-dns-or-certificate) |
| A key was published, lost or used by somebody else | [9](#9-leaked-or-lost-secret) |
| An installer that nobody here published | [9](#an-installer-that-is-not-ours) |
| Somebody else read the messages of the form | [10](#10-personal-data-exposed) |

## 3. Personal data left in a document
The most serious fault: the copies are made to be shared.

**Stop the damage**
1. Tell the user not to share the copies of that run. If one is already out, whoever received it must delete it.
2. Never ask for the real document. Ask for the format, the type of data, the app version, what was under "files to check", and a page with the same layout and invented data.

**Find out which case it is**
1. Under "files to check"? The app had said so: the user looks at the reason.
2. A known limit? Pictures in a DOCX, small pictures in a PDF, file names: [open points](specifications.md#12-open-points). Documents not in Italian: [section 6](specifications.md#italian-only).
3. Otherwise reproduce it with the invented page. It needs Ollama, the model and the Python environment ("Development" in [CLAUDE.md](../CLAUDE.md#development)). With `ollama serve` running and the page alone in `/tmp/doc-in`, from the repo root:
   - `engine/venv/bin/python -m engine.processor --input /tmp/doc-in --output /tmp/doc-out`
4. Run it three times. Always missed: a gap in the prompt or in the code. Now and then: the model varies, and a safety net helps only for data with a fixed format. More in "Known limitation", [engine.md](../.claude/rules/engine.md#key-design-rules).

**Fix**
1. An earlier version did it right, and many documents are touched? Take the bad version back first ([section 5](#a-bad-version-is-out)).
2. Add a test with the invented data in `tests/engine/`, correct `engine/`, release a new version.
3. Check: the invented page comes out clean three times and `scripts/verify_test_corpus.py` passes (how to run it is at its top).
4. Tell who reported it, and everybody else in the notes of the release ([how](../.claude/rules/release.md#release)), with the documents to check again. There is no list of users: the notes and the "New version available" link, shown when the app starts, are the only channels.

## 4. The local AI does not work
It happens on the user's computer: these are the steps to send them. The documents are not at risk, because no copy is written without the model.

**"Local AI engine did not start"**
1. Click "Try again": the first start can be slow.
2. Restart the computer: another program may hold port 11434.
3. See the real error, on a Mac from the Terminal:
   - `"/Applications/Doc Anonymizer.app/Contents/Resources/bin/ollama" serve`
   - "address already in use": an Ollama or another program is on the port. Close it.
   - The system stops it: [section 5](#5-broken-release-or-installer).
4. Look in the antivirus: it can block `ollama` or `engine-bin`. Allow both.

**The model does not download**
1. Read the reason after "Model download failed:", it is the one of Ollama. Versions up to 1.6.3 say only "pull failed" or "pull ended without success".
2. Free about 10 GB of disk and check the connection: a company network can block `registry.ollama.ai`. Then "Try again" and "Download AI model".
3. If the user has their own Ollama, the app uses that one, and an old one may not know the model. Update it, or close it and click "Try again", so the app starts its own.
4. It fails for everybody? Check that the library still has the model. Expected: `200`.
   - `curl -sS -o /dev/null -w '%{http_code}\n' https://registry.ollama.ai/v2/library/gemma4/manifests/e2b`
   - Not 200 while ollama.com opens: the model was removed or renamed. Who has it keeps working. The fix is a new version with another model (`DEFAULT_MODEL` in `electron/ollama.js` and `engine/llm_client.py`), once the test documents pass on it.

**The run stops, or files are skipped with "LLM call failed"**
1. Close other heavy programs: with little free memory the model is slow or gets closed, and each answer has a [time limit](specifications.md#calls-to-the-model).
2. Click "Start" again. Still failing: start the app from the Terminal and read the messages.
   - `"/Applications/Doc Anonymizer.app/Contents/MacOS/Doc Anonymizer"`

## 5. Broken release or installer
**The system refuses to open it.** The installers are not signed, so a good version can be stopped too. There is no certificate that can expire.
- macOS: try to open it once, then System Settings → Privacy & Security → "Open Anyway" → "Open".
- Windows: "More info" → "Run anyway".
- Say it only to who downloaded the file from the releases of this repository. In doubt compare its checksum ([section 9](#an-installer-that-is-not-ours)).

### A bad version is out
1. Stop offering it, with its number in place of `v1.2.3`. Nothing is deleted. Undo: the same command with `--prerelease=false --latest`.
   - `gh release edit v1.2.3 -R DanieleBelfiore/doc-anonymizer --prerelease`
2. Check which version the site and the app offer now. Expected: the last good one. If not, run the command above on the good tag, with `--latest` in place of `--prerelease`.
   - `gh api repos/DanieleBelfiore/doc-anonymizer/releases/latest --jq .tag_name`
3. Who already installed it keeps it: the app never updates itself and never proposes an older version. They install the good one by hand.
4. Correct the code on `develop` and release ("Release" in [release.md](../.claude/rules/release.md#release)). The new version gets a higher number and becomes the latest by itself.
5. Check: install it on each system, run it on `test_input/`, open the copies of a PDF, a scan and a DOCX.
6. Tell: write in the notes of the bad version what is wrong and which one to use.

**The build failed.** Users see nothing: the release comes out only when all three systems are built. Open the run of "Build and Release" and read the first red step.
- A download that failed (Ollama, Tesseract, npm, pip): "Re-run jobs" → "Re-run failed jobs", possible for 30 days.
- The code, or a machine updated by GitHub (the workflow asks for the "latest" ones): correct it on `develop`, new pull request.

**No release after a merge.** The run says "none, no release": only documentation or test commits, or `[skip release]` in the newest one. No run at all: only the site or Markdown files changed.

## 6. Site down or broken
**Down**
1. Netlify has a fault: wait. The installers stay on the [releases page](https://github.com/DanieleBelfiore/doc-anonymizer/releases).
2. The other sites of the owner are down too: the monthly limits of the Netlify plan, shared by all, are used up. Look at Netlify → team → "Usage & billing". Wait for the new month, or change plan (a cost, the owner decides).

**Broken after a deploy**
1. GitHub → Actions → [Rollback](https://github.com/DanieleBelfiore/doc-anonymizer/actions/workflows/rollback.yml) → "Run workflow", empty field, "Run workflow". It publishes the deploy before the live one. Running it again goes one more step back.
   - Netlify can delete deploys after 30 days: if no older one is left, undo the change on `develop` and merge.
   - GitHub is down: Netlify → [Deploys](https://app.netlify.com/projects/doc-anonymizer/deploys) → the good one → "Publish deploy".
2. What it does not bring back: the app and its releases, the daily counter of the form, the variables. An old deploy should run with the variables of its day (not tried): with a key revoked since then the form fails.
3. Correct it on `develop` before the next merge: the next deploy publishes the fault again.
4. Something on the page does not load: open the browser console. "Content Security Policy" means a script or an address that `netlify.toml` does not list: roll back, then correct it. Statistics that do not load break nothing else.
5. Check: `/`, `/en/` and an invented address (404 page) open, "Scarica" leads to the latest release, then the form.

## 7. Contact form
1. Send a test. It is a real message: it reaches the owner and counts for the limits.
   - `curl -sS -o /dev/null -w '%{http_code}\n' -X POST https://doc-anonymizer.danielebelfiore.dev/api/contact -H 'accept: application/json' --data 'name=Test&email=test@example.com&message=Runbook check'`
2. Read the answer:

| Answer | Meaning | What to do |
|---|---|---|
| 200 and the email arrives | it works | nothing |
| 200 and no email | Resend took it | Resend → Emails, read the state. Delivered: look in the spam. Otherwise check `CONTACT_TO` |
| 429 | a [limit](specifications.md#9-contact-form) was reached | wait: 10 minutes for one address, midnight UTC for the daily one, which also stops a flood |
| 500 | a variable is missing, the counter does not answer, or Resend cannot be reached | [variables](https://app.netlify.com/projects/doc-anonymizer/configuration/env), then the function log, then the status pages |
| 502 | Resend refused | in Resend look at [API keys](https://resend.com/api-keys) (revoked), Emails (quota used up, also by other sites), [Domains](https://resend.com/domains) (sender no longer verified) |
| 404 | the function is not in the deploy | [roll back](#6-site-down-or-broken) |

3. Changed a variable? It needs a new deploy: "Deploy again" in [section 9](#9-leaked-or-lost-secret).
4. The messages refused meanwhile are lost: the site does not keep them, so nobody can be told.
5. The form is also tried after every deploy, and once a week by the check of all the sites on the owner's Mac.

## 8. Domain, DNS or certificate
`danielebelfiore.dev` and its DNS are on Cloudflare. Other products and the sender of the form's emails use the same domain. Meanwhile <https://doc-anonymizer.netlify.app> opens the same site.

1. Expired: [Cloudflare](https://dash.cloudflare.com) → Domain Registration → renew.
2. Check the record. Expected: `doc-anonymizer.netlify.app.` Otherwise put it back in Cloudflare → the domain → DNS.
   - `dig +short CNAME doc-anonymizer.danielebelfiore.dev`
3. Certificate: Netlify → project → Domain management → HTTPS → renew it. It works only with the record in place.

## 9. Leaked or lost secret
Order: make the new one, put it in place, deploy, check, revoke the old one. **Somebody is already using it: revoke first**, and the form or the deploys stay down meanwhile.

| Name | Where it lives | Where to make a new one | What stops when it changes |
|---|---|---|---|
| `RESEND_API_KEY` | Netlify variables | [Resend → API keys](https://resend.com/api-keys), sending access only | the form (502) until the next deploy. The account serves other sites: check that they do not use the same key before deleting it |
| `CONTACT_TO`, `CONTACT_FROM` | Netlify variables | not secret: an inbox of the owner, a sender on a domain verified in Resend | the form, when wrong |
| `SYNTHETIC_TEST_TOKEN` | Netlify variables, GitHub secret, weekly check on the owner's Mac | invented: `openssl rand -hex 32` | the last step of the deploy and the weekly check. Same value on all the owner's sites with a form: change it on all. Who has it can only send mails to a test address |
| `NETLIFY_AUTH_TOKEN` | GitHub secret | [Netlify → User settings → Applications](https://app.netlify.com/user/applications) → Personal access tokens | deploy and rollback, here and in the other repositories, which use the same one. It opens all the sites: when leaked, revoke first |
| `NETLIFY_SITE_ID` | GitHub variable | not secret: Netlify → Project configuration | deploy and rollback, when wrong |
| `GH_TOKEN` (`github.token`) | made by GitHub for each run | nothing to do, it ends with the run | nothing |

Where to put them: [Netlify variables](https://app.netlify.com/projects/doc-anonymizer/configuration/env), [GitHub secrets and variables](https://github.com/DanieleBelfiore/doc-anonymizer/settings/secrets/actions).

**Deploy again.** A Netlify variable reaches the form only with a new deploy:
- GitHub → Actions → [Site](https://github.com/DanieleBelfiore/doc-anonymizer/actions/workflows/site.yml) → "Run workflow", branch `main`, "Run workflow". It publishes the site as it is on `main`, nothing from `develop` and no app release. After a rollback it brings back the version that was rolled back;
- check: the deploy is green to its last step, "Synthetic form check".

### An installer that is not ours
1. Hide the release. Nothing is deleted, `--draft=false` shows it again.
   - `gh release edit v1.2.3 -R DanieleBelfiore/doc-anonymizer --draft`
2. Change the GitHub password, close the other [sessions](https://github.com/settings/sessions), revoke the unknown [tokens](https://github.com/settings/tokens) and [apps](https://github.com/settings/applications).
3. Look for files changed after the run that built their version, and compare checksums with a downloaded installer:
   - `gh api repos/DanieleBelfiore/doc-anonymizer/releases --jq '.[] | .tag_name, (.assets[] | "\(.updated_at) \(.name) \(.digest)")'`
4. Check that `main` holds only known commits, publish a new version, and say in its notes and on the site which file was false.

## 10. Personal data exposed
- **Documents:** only on the user's computer. The controller is the user or their employer, not the owner of the app: tell them what [section 3](#3-personal-data-left-in-a-document) says.
- **Messages of the form** (name, email, text): in the owner's mailbox and in Resend. The owner is the controller.

Somebody else got to the messages:
1. Close the access: password of the account, open sessions, key ([section 9](#9-leaked-or-lost-secret)).
2. Keep the evidence before cleaning up: times, access log of the account, which messages were visible.
3. Write down which data and how many people.
4. Notify the [Garante](https://servizi.gpdp.it/databreach/s/) within 72 hours of becoming aware, unless a risk for people is unlikely (GDPR art. 33). High risk: tell the people too (art. 34).
5. Write it in the log below, notified or not (art. 33.5), without names.

## 11. Accounts
All belong to the owner of the product. The Ollama library needs none.

| Console | Account | Shared with |
|---|---|---|
| GitHub | the owner's, `DanieleBelfiore` | the owner's other repositories |
| Netlify | the owner's team | almost all the owner's sites |
| Resend | the owner's personal one, not the one of the personal trainer activity | the products that send from `danielebelfiore.dev` |
| Cloudflare | the owner's | the domain and the products on it |

## 12. Never do
- **Delete a tag, or use a number twice.** The next version is counted from the last tag, and the app compares numbers: users would never see the correction.
- **Ask for a user's real document**, not even to reproduce a fault. It would leave their computer because of us.
- **Weaken a safety net or cut the examples in the prompt to stop a false find.** One date too many costs less than a name left.
- **Make the repository private to hide a leaked key.** The key stays valid, while downloads and version check stop. Revoke it.
- **Merge to `main` in a hurry without reading what waits on `develop`.** The merge publishes all of it.

## 13. Drills
| Procedure | Last try | Result |
|---|---|---|
| Rollback of the site | Never | the workflow has no run |
| Taking back a bad version | Never | |
| Reproducing a miss on the real model | Not recorded | on 2026-12-22 the owner's Mac has no Ollama: install it and download the model first |
| Opening an unsigned installer, macOS and Windows | Never | |
| Changing a key and deploying again | Never | |
| Form in test mode | 2026-11-05, last deploy | good |
| Domain and certificate | Never | |

## 14. Log of faults
| Date | What happened | Cause | How it was fixed | Check added |
|---|---|---|---|---|
| 2026-12-22 | Found in a review, nobody reported it: the Windows version skips scans, up to 1.6.3 | its OCR has no Italian | in the code, out with 1.6.4 | each build reads a picture in Italian |
| 2026-12-22 | Found in a review, nobody reported it: personal data stays in hidden parts of PDF and DOCX copies, up to 1.6.3 | those parts were not read | in the code since 2026-12-23, out with 1.6.4: notes in [releases/1.6.4.md](releases/1.6.4.md), warning for the old version in [releases/1.6.3-warning.md](releases/1.6.3-warning.md) | tests in `tests/engine/` |
