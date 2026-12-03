# Panel · Chinese manga reader

A private, single-user website for learning simplified Chinese from manga PDFs. The prototype uses **real PDF rendering, real embedded text extraction, real PaddleOCR, and a locally imported CC-CEDICT dictionary**. The library starts empty; no manga or dictionary answers are simulated.

## Run locally

Python 3.11 or 3.12 is recommended. From this directory:

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.lock
uv pip install --python .venv/bin/python --no-deps -e .
.venv/bin/python scripts/import_dictionary.py --download
.venv/bin/python scripts/dev.py
```

Open **http://127.0.0.1:8000**. The launcher starts the API and exactly one background worker. Stop both with Ctrl+C. Initial OCR model downloads require internet access and may take several minutes; later recognition and dictionary lookup run locally. Models are cached in `data/models`. The installed dictionary has 125,497 entries at the time of development; the upstream count changes.

For development tests, install `uv pip install --python .venv/bin/python -e '.[test]'`, then run `.venv/bin/pytest -q`. The test suite creates isolated synthetic PDFs and explicit test dictionary fixtures in temporary storage; these never appear in the application library.

To run without OCR dependencies: `uv pip install --python .venv/bin/python -e .`. Embedded text PDFs still work. Scanned pages are displayed with an explicit OCR error and support manual text entry. The UI never substitutes sample recognition.

## Use

1. Upload a PDF (up to 100 MB, 1,000 pages). Progress includes upload percentage and processed page count. Completed pages can be opened while the rest process. Invalid/encrypted PDFs and OCR failures have visible errors and retry controls.
2. Open a cover to read. Zoom scales the image and normalized SVG overlay together. Reading position and page direction persist across devices on the same server. Page numbers always follow PDF order; the direction setting changes left/right keyboard navigation. There is one page on screen at a time.
3. Hover a Chinese character for dictionary candidates on desktop; click to pin it. Tap on mobile. Choose a matching multi-character word, or select a character range in the dictionary panel. Correct text and look it up again as needed.
4. Click a dictionary match to save. Edit Chinese, tone-mark pinyin, meaning, and an optional sentence first. A recognized line is offered for explicit reuse; it is not assumed to be a complete, reliable sentence. Missing context can be typed manually.
5. Search, edit, or remove vocabulary in its tab. Chinese + pinyin pairs are unique; duplicate saves produce a visible message. Different readings can be saved separately.
6. Export all words or a selected subset. Import the UTF-8 TSV into Anki Desktop using a five-field note type: **Chinese, Pinyin, English, Example, Source**. Map columns in that order. The file includes Anki directives for tab separation, plain text, and field names, without a data header row. Keep HTML disabled. Add the desired fields to your card template and sync to mobile.

Deleting a document removes its PDF and page images but keeps vocabulary with the captured source title and page. Personal vocabulary entries can also be added without a document.

### Improve an existing page

Choose **Re-read page** in the reader to regenerate OCR from the PDF with the new character alignment. Choose **Re-read area**, then drag a box around a complete line or speech bubble (mouse or touch). Press Escape or the selection button again to cancel. A tighter crop gives the detector more pixels for that text without increasing its maximum input size.

Re-read jobs are durable and processed by the same single worker. The UI shows that recognition is pending, and resumes polling if you reload the page. Existing text remains available until a successful result arrives. An empty recognition result, timeout, or memory failure keeps the old text. An area re-read keeps character runs outside the selected area; boundaries may split a line into separate lookup contexts. Source resolution still matters: upscaling a blurry scan cannot recover lost strokes.


## Architecture

- **Frontend:** buildless HTML, CSS, and vanilla JavaScript served by FastAPI. No Node runtime or CDN is needed. This replaces the initially proposed React/PDF.js frontend to keep the first prototype and deployment smaller.
- **API:** FastAPI handles password sessions, streamed uploads, library metadata, dictionary lookup, vocabulary, and export.
- **PDF rendering:** pypdfium2 renders page JPEGs and thumbnails on the worker. The browser reads those images rather than downloading a full PDF. Rendered pages are capped at 3,200 pixels on the longest edge; zoom above that resolution enlarges the image rather than re-rendering more detail.
- **Text extraction:** usable Chinese text and per-character coordinates come from PDFium. Pages without usable Chinese text go through PaddleOCR PP-OCRv5, including vertical text. The current heuristic chooses one extraction method per page, so mixed pages with a small selectable Chinese header over scanned dialogue may require further work.
- **OCR:** PP-OCRv5 **mobile detection** with the stronger **server recognition** model. Detection alone is capped at 960 pixels; line recognition crops retain the source rendering resolution. Batch size is one with one CPU thread. Every page runs in a separate process under a 1,536 MB RSS watchdog and 180-second timeout. The child exits after that page, releasing all native model allocations. Model files are cached on disk, not retained in the worker RAM. CPU MKL-DNN is disabled because of an inference compatibility error with the tested Paddle runtime. Character positions now come from the recognizer’s token alignment, rather than equal-width line subdivisions. Dictionary lookup lists ordinary readings before capitalized proper-name readings, while retaining both. They are still model estimates and can be wrong. Stylized fonts, blur, and tiny source images need real-manga testing. Missing character positions stay missing rather than being fabricated.
- **Jobs:** SQLite records a durable queue and page-level results. Pages are processed sequentially. An OS file lock prevents a second worker, and a second lock prevents overlapping OCR jobs sharing the model cache. Page images, thumbnails, and PDF bitmaps are closed explicitly before OCR and after each page. The worker resumes interrupted jobs on restart. OCR errors preserve readable pages and are retryable.
- **Storage:** SQLite in WAL mode and files under `READER_DATA` (default `./data`). A persistent Docker volume holds the database, originals, page images, models, and session key.
- **Dictionary:** CC-CEDICT indexed locally by simplified Chinese. All dictionary matches containing the selected character, up to eight characters long, are offered. This is dictionary matching, not context-aware disambiguation; readings and meanings must be chosen by the reader. Rare characters, names, slang, and sentence reconstruction remain imperfect.

## Deploy on a cloud server

This repository prepares a conventional Docker server deployment. It has **not** purchased a server, connected a domain, or published an internet-facing app.

Choose an x86-64 Linux VPS with about 8 GB RAM initially and persistent disk. Install Docker Engine and the Compose plugin, copy the project onto it, then:

```bash
cp .env.example .env
```

Edit `.env`: set a long unique `READER_PASSWORD`, your `READER_DOMAIN`, and `READER_SECURE_COOKIE=1`. Point the domain's DNS to the server. Permit inbound TCP 80/443 for Caddy; keep 8000 closed externally.

```bash
docker compose build
docker compose up -d app worker
docker compose exec app python scripts/import_dictionary.py --download
docker compose --profile https up -d
docker compose logs -f worker
```

Caddy obtains HTTPS certificates and proxies requests to the app. PDFs and vocabulary require the signed, HTTP-only session cookie. Login attempts are limited in process memory; there is one password, no public registration, and no password reset service. Caddy is the only public service. The app binds to server loopback port 8000 for local diagnostics. The container runs as a non-root user; credentials remain in `.env`, which is ignored by Git and Docker build context.

For a local Docker trial, set `READER_SECURE_COOKIE=0` and start only `app worker`; use http://127.0.0.1:8000. Set it back to `1` for HTTPS production.

A planning budget is approximately €12–15/month before tax for a low-cost European server, backups, networking, and an ordinary domain averaged over a year. This is not a provider quote. Region, storage growth, and provider pricing affect the actual bill. OCR/dictionary software has no per-page or per-lookup fee. Validate access speed from your usual location before choosing a region.

### Backups and updates

Keep off-server backups of SQLite and `documents/`; models and the dictionary can be downloaded again. Do not treat Docker volumes as backups. A helper uses SQLite's backup API and archives document files:

```bash
docker compose stop worker
docker compose exec app python scripts/backup.py /tmp/backups
docker compose cp app:/tmp/backups ./backups
docker compose start worker
```

Pause uploads/deletions while this backup runs. Copy the archive to independent storage and test restoring it to an empty data volume. Backups contain your PDFs, vocabulary, and session signing key; store them privately. Host snapshots are another option, but consistency and restore testing still matter.

For updates, back up first, then `docker compose build` followed by `docker compose --profile https up -d`. Named data volumes persist. **Do not run `docker compose down -v` unless you intend to erase stored data.**

## OCR memory incident and limits

The initial language-based PaddleOCR defaults selected server models and full-size detector inputs. Kernel logs confirmed repeated Python OOM kills at roughly 8–10 GB RSS. Do not use the former unrestricted OCR configuration. It has been replaced by a small detector, bounded detection inputs, batch-one recognition, and a monitored process per page. The stronger recognition model is used only on individual text crops; the full-size server detector remains disabled.

The local RSS watchdog samples the OCR process tree every 50 ms; it can briefly overshoot its threshold and is not a kernel hard limit. Docker additionally limits the entire worker container to **2 GB RAM**, with no extra swap allowance, one CPU, and one replica. A memory or timeout failure leaves the image readable and reports an error instead of silently substituting OCR data. The worker process itself is small; the OCR child is the component being measured.

The default environment settings are `READER_OCR_MEMORY_MB=1536` and `READER_OCR_TIMEOUT=180`. Keep them at the tested defaults. Per-page measurements are saved beside rendered pages as `page-N.ocr-metrics.json`. Before testing a whole volume, run a single-page check:

```bash
.venv/bin/python scripts/make_test_pdf.py
.venv/bin/python scripts/check_ocr.py
```

This uses a clearly labeled synthetic page containing horizontal and vertical text. The check is guarded by the same memory watchdog as production; it does not add anything to your library.

## Verification and prototype limits

- Eighteen passing integration, geometry, quality, and resource-limit tests exercise actual PDF rendering/text extraction (including cropped pages and all four rotations), dictionary candidate matching and tone conversion, save/edit/search/delete, duplicate protection, remembered page/direction, selected/all TSV exports, invalid files, authentication, and cross-origin rejection. Resource tests verify that excess memory and time stop the child, and that concurrent OCR jobs are blocked. Quality tests cover mixed-width model alignment, partial-area coordinate mapping, re-read job validation and failure preservation, and ordinary readings before surnames.
- OCR version 2 passes the complete **one-page scanned PDF → OCR → real dictionary → saved vocabulary → Anki TSV** check, including horizontal and vertical Chinese, at **772.6 MB peak RSS / 5.23 seconds** with cached models. One uploaded textbook page was also re-read at **757.1 MB / 10.29 seconds**, and a selected-area re-read preserved other lines at **554.4 MB / 3.42 seconds**. The character boxes on a mixed Latin/Chinese line were inspected against the rendered glyphs. The uploaded source image is only 391 × 562 pixels; its ambiguous birthday line remains imperfect. This is not a quantified accuracy benchmark or evidence of matching Pleco.
- JavaScript syntax and a live local HTTP response were checked. Browser visual/interaction QA could not run because the browser-control host was unavailable. Desktop/mobile layout and overlay interaction still need a browser check.
- Docker is unavailable in the development environment, so the image and Compose deployment have not been executed here.
- Zoom beyond the stored page resolution, model-estimated OCR character alignment, mixed scanned/selectable pages, and dictionary word disambiguation are prototype limitations. Reading direction currently controls keyboard page turns, not a two-page spread.
- No email, analytics, cloud OCR service, or external LLM is required. Model and dictionary setup connect to their upstream download hosts; PDFs are processed on your own server.

## Credits

Dictionary data: [CC-CEDICT / MDBG](https://www.mdbg.net/chinese/dictionary?page=cedict), **Creative Commons Attribution-ShareAlike 4.0**. The importer stores original readings and definitions without editorial changes; tone numbers are converted for display. If distributing modified dictionary data, retain attribution and follow the upstream share-alike license.

OCR: [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR). PDF processing: [pypdfium2 / PDFium](https://github.com/pypdfium2-team/pypdfium2). Their licenses and bundled third-party notices apply when distributing the application image.
