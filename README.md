# Local Assessment Quiz Trainer

A local web app for practicing an extracted assessment question bank. It reads questions from a bundled SQLite database, shows one question at a time, checks the selected answer immediately, and remembers practice progress in the browser.

> This repository includes an extracted question database and image crops for local study. The original PDF file and any local source file paths are not included.

## Features

- Local-only Python HTTP server; no external service required.
- SQLite-backed question bank.
- Three question categories:
  - 言语理解推理题：321 questions
  - 资料分析题：254 questions
  - 图形推理题：152 questions
- 727 total questions.
- 450 image crops for chart / figure questions.
- Immediate answer checking with explanation display.
- Previous / next question navigation.
- Category filter.
- Question-number navigator with pagination, 50 questions per page.
- Browser `localStorage` progress memory:
  - unanswered questions remain white
  - answered correctly questions are green with ✅
  - answered incorrectly questions are red with ❌
- Per-question **重新回答** button.
- Full question-bank **重置** button.

## Quick start

```bash
cd beisen-quiz-web
python3 server.py
```

Then open:

```text
http://127.0.0.1:8000
```

Python 3.9+ is recommended.

## Project structure

```text
.
├── data/
│   ├── questions.db          # SQLite question database
│   └── questions.json        # JSON export for inspection / debugging
├── scripts/
│   └── extract_pdf.py        # Optional PDF extraction script
├── static/
│   ├── app.js                # Front-end quiz logic
│   ├── index.html            # Main page
│   ├── styles.css            # Styles
│   └── assets/crops/         # Cropped images for figure/chart questions
├── server.py                 # Local API and static-file server
└── README.md
```

## Data model

The SQLite database contains:

- `metadata`
  - generation metadata
  - source PDF local path is intentionally omitted for privacy
- `questions`
  - category
  - question stem
  - options JSON
  - answer
  - explanation
  - source PDF page range
  - related image crop paths

## API endpoints

The local server exposes simple JSON APIs:

- `GET /api/health`
- `GET /api/categories`
- `GET /api/questions?category=全部`
- `GET /api/question?id=1`
- `POST /api/answer`

Example answer request:

```bash
curl -X POST http://127.0.0.1:8000/api/answer \
  -H 'Content-Type: application/json' \
  -d '{"id":1,"choice":"D"}'
```

## Regenerating the database from your own PDF

The bundled database is ready to use. If you want to regenerate it from a PDF that has a similar structure, install dependencies first:

```bash
pip install pdfplumber pillow
```

The image-cropping step also requires Poppler's `pdftoppm` command.

On macOS:

```bash
brew install poppler
```

Then run:

```bash
python3 scripts/extract_pdf.py /path/to/source.pdf .
```

If `pdftoppm` is not on `PATH`, provide it explicitly without modifying the script:

```bash
PDFTOPPM_BIN=/path/to/pdftoppm python3 scripts/extract_pdf.py /path/to/source.pdf .
```

The extraction script intentionally avoids hard-coding or storing local absolute paths in the generated database.

## Privacy notes

- The app stores practice progress only in the browser's `localStorage`.
- No account, token, cookie, or server-side personal data is required.
- The generated database does not store the original local PDF path.
- Machine-specific files such as `.DS_Store`, `__pycache__`, and SQLite WAL/SHM files are ignored by `.gitignore`.

## Legal / usage note

This project is intended for personal learning and local practice. If you publish or redistribute extracted question-bank content, make sure you have the right to do so and comply with the applicable copyright and platform rules.
