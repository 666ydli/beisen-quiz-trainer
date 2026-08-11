#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract Beisen PDF question bank into SQLite and image crops."""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
from PIL import Image

CATEGORY_NAMES = ["言语理解推理题", "资料分析题", "图形推理题"]
ANSWER_RE = re.compile(r"^(正确答案|答案)\s*[:：]\s*([A-E])\b", re.I)
OPTION_RE = re.compile(r"^([A-E])\s*[:：]\s*(.*)")
NUM_RE = re.compile(r"^\d{1,4}$")
CONCLUSION_RE = re.compile(
    r"(所以|因此|故|由此|故而|综上|可知|本题|选择|答案|选项).{0,30}"
    r"(选|选择|答案|正确|错误|符合|不符|应选|为\s*[A-E]|[A-E][。\.，,]?)"
)

DATA_QSTART_RE = re.compile(r"^(下[图表]|根据|以下是|图表|近[几年年]|[A-Z0-9]{1,6}\s*公司|[A-Z0-9]{1,8}\s*集团|[A-Z0-9]{1,8}\s*是|[A-Z]\s*和\s*[A-Z]|\d{4}\s*年|\d+\s*月份|生产价格指数)")

@dataclass
class Line:
    idx: int
    page: int
    text: str
    x0: float
    top: float
    bottom: float


def norm_text(s: str) -> str:
    s = s.replace("\u3000", " ").strip()
    s = re.sub(r"\s+", " ", s)
    return s


def extract_lines(pdf_path: Path):
    lines = []
    page_heights = {}
    image_boxes = {}
    with pdfplumber.open(str(pdf_path)) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            page_heights[pno] = float(page.height)
            image_boxes[pno] = []
            for img in page.images:
                # pdfplumber image dict uses top/bottom coordinates from top of page
                image_boxes[pno].append({
                    "x0": float(img.get("x0", 0)),
                    "x1": float(img.get("x1", page.width)),
                    "top": float(img.get("top", 0)),
                    "bottom": float(img.get("bottom", page.height)),
                })
            try:
                raw_lines = page.extract_text_lines(layout=False, strip=True, return_chars=False) or []
            except TypeError:
                raw_lines = []
            for l in raw_lines:
                t = norm_text(l.get("text", ""))
                if not t:
                    continue
                lines.append(Line(len(lines), pno, t, float(l.get("x0", 0)), float(l.get("top", 0)), float(l.get("bottom", 0))))
    return lines, page_heights, image_boxes


def is_category(t):
    return t in CATEGORY_NAMES


def find_option_start(lines, start, ans_idx):
    # Identify the last coherent option block before the answer line.
    option_starts = []
    for i in range(start, ans_idx):
        m = OPTION_RE.match(lines[i].text)
        if m:
            option_starts.append((i, m.group(1).upper()))
    if not option_starts:
        return None
    # From each A line, see whether B and at least one of C/D follows before answer.
    candidates = []
    for pos, (i, key) in enumerate(option_starts):
        if key != "A":
            continue
        keys = [k for j, k in option_starts[pos:]]
        if "B" in keys and ("C" in keys or "D" in keys or len(keys) >= 2):
            candidates.append(i)
    if candidates:
        return candidates[-1]
    # Fallback: earliest option in the last run of increasing option letters.
    return option_starts[0][0]


def find_stem_start(lines, prev_ans_idx, opt_start, ans_idx):
    lo = (prev_ans_idx + 1) if prev_ans_idx is not None else 0
    hi = (opt_start - 1) if opt_start is not None else (ans_idx - 1)
    if hi < lo:
        return lo

    # Prefer explicit question number lines (common in data and graph sections).
    for i in range(hi, lo - 1, -1):
        t = lines[i].text
        if NUM_RE.match(t) and lines[i].x0 < 130:
            # Avoid standalone numbers that are clearly calculation leftovers by requiring useful text after it.
            if i + 1 <= hi and not ANSWER_RE.match(lines[i+1].text) and not OPTION_RE.match(lines[i+1].text):
                return i

    # Data-analysis questions often restart without a visible number after calculation-only analysis.
    # In that section, prefer the last line that clearly introduces a new chart/table question.
    cat = current_category_at(lines, hi) if hi >= 0 else "未分类"
    if cat == "资料分析题":
        last_qstart = None
        for i in range(lo, hi + 1):
            if DATA_QSTART_RE.match(lines[i].text):
                last_qstart = i
        if last_qstart is not None:
            return last_qstart

    # Otherwise, split after the previous analysis conclusion.
    last_conclusion = None
    for i in range(lo, hi):
        t = lines[i].text
        if CONCLUSION_RE.search(t):
            last_conclusion = i
    if last_conclusion is not None and last_conclusion + 1 <= hi:
        return last_conclusion + 1

    # If the previous answer has an empty analysis marker, skip it.
    for i in range(lo, min(hi + 1, lo + 4)):
        if lines[i].text.startswith("解析") and i + 1 <= hi:
            return i + 1

    # Fallback to the first non-category/instruction line.
    i = lo
    while i <= hi and (is_category(lines[i].text) or lines[i].text.startswith("图形题选项")):
        i += 1
    return i


def current_category_at(lines, idx):
    cat = "未分类"
    for i in range(0, idx + 1):
        if is_category(lines[i].text):
            cat = lines[i].text
    return cat


def parse_questions(lines):
    ans_indices = []
    for i, line in enumerate(lines):
        m = ANSWER_RE.match(line.text)
        if m:
            ans_indices.append((i, m.group(2).upper()))

    rough = []
    prev_ans = None
    for ans_idx, ans in ans_indices:
        opt_start = find_option_start(lines, (prev_ans + 1) if prev_ans is not None else 0, ans_idx)
        stem_start = find_stem_start(lines, prev_ans, opt_start, ans_idx)
        # Skip any category/instruction immediately before actual stem but keep numeric line if present.
        while stem_start < ans_idx and is_category(lines[stem_start].text):
            stem_start += 1
        rough.append({"answer_idx": ans_idx, "answer": ans, "option_start": opt_start, "stem_start": stem_start})
        prev_ans = ans_idx

    questions = []
    for n, r in enumerate(rough, 1):
        ans_idx = r["answer_idx"]
        answer = r["answer"]
        opt_start = r["option_start"]
        stem_start = r["stem_start"]
        next_start = rough[n]["stem_start"] if n < len(rough) else len(lines)

        # Determine question number and stem lines.
        qno = None
        stem_line_start = stem_start
        if stem_line_start < ans_idx and NUM_RE.match(lines[stem_line_start].text):
            qno = int(lines[stem_line_start].text)
            stem_line_start += 1
        # Drop graph instruction if it got pulled in.
        while stem_line_start < ans_idx and lines[stem_line_start].text.startswith("图形题选项"):
            stem_line_start += 1

        if opt_start is not None and opt_start >= stem_line_start:
            stem_lines = lines[stem_line_start:opt_start]
            opt_lines = lines[opt_start:ans_idx]
        else:
            stem_lines = lines[stem_line_start:ans_idx]
            opt_lines = []

        # Parse options; continuations are appended to last option.
        options = []
        cur = None
        for line in opt_lines:
            m = OPTION_RE.match(line.text)
            if m:
                if cur:
                    options.append(cur)
                cur = {"key": m.group(1).upper(), "text": m.group(2).strip()}
            else:
                if cur:
                    cur["text"] = (cur["text"] + " " + line.text).strip()
        if cur:
            options.append(cur)
        if not options:
            # Image-only option blocks. Include E because the PDF notes image choices are top-to-bottom A-E.
            options = [{"key": k, "text": k} for k in ["A", "B", "C", "D", "E"]]

        # Analysis: after answer line up to next stem start, excluding category headings/instructions that start the next section.
        analysis_lines = []
        for line in lines[ans_idx + 1:next_start]:
            if is_category(line.text) or line.text.startswith("图形题选项"):
                continue
            analysis_lines.append(line)
        analysis_text = "\n".join(l.text for l in analysis_lines).strip()
        analysis_text = re.sub(r"^解析\s*[:：]?\s*", "", analysis_text).strip()

        stem_text = "\n".join(l.text for l in stem_lines).strip()
        stem_text = re.sub(r"^解析\s*[:：]?\s*", "", stem_text).strip()

        start_line = lines[stem_start] if stem_start < len(lines) else lines[ans_idx]
        ans_line = lines[ans_idx]
        questions.append({
            "seq": n,
            "category": current_category_at(lines, stem_start),
            "source_number": qno,
            "stem": stem_text,
            "options": options,
            "answer": answer,
            "analysis": analysis_text,
            "page_start": start_line.page,
            "page_end": ans_line.page,
            "line_start_idx": stem_start,
            "answer_line_idx": ans_idx,
            "crop_start_top": max(0, start_line.top - 8),
            "answer_top": ans_line.top,
        })
    return questions


def resolve_pdftoppm() -> str:
    """Return the pdftoppm executable without hard-coding a local user path.

    Set PDFTOPPM_BIN=/path/to/pdftoppm if Poppler is installed in a non-standard
    location. Otherwise the script uses pdftoppm from PATH. Keeping this dynamic
    avoids committing machine-specific or private local filesystem paths.
    """
    configured = os.environ.get("PDFTOPPM_BIN")
    if configured:
        return configured
    found = shutil.which("pdftoppm")
    if found:
        return found
    raise RuntimeError(
        "pdftoppm not found. Install Poppler or set PDFTOPPM_BIN=/path/to/pdftoppm."
    )


def render_page(pdf_path: Path, page_no: int, out_dir: Path, dpi=160):
    out_dir.mkdir(parents=True, exist_ok=True)
    expected = out_dir / f"page-{page_no:03d}.png"
    if expected.exists():
        return expected
    with tempfile.TemporaryDirectory() as td:
        prefix = Path(td) / "page"
        cmd = [
            resolve_pdftoppm(),
            "-f", str(page_no), "-l", str(page_no), "-r", str(dpi), "-png", str(pdf_path), str(prefix)
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        produced = next(Path(td).glob("page-*.png"))
        produced.replace(expected)
    return expected


def crop_images(pdf_path: Path, out_root: Path, questions, page_heights, image_boxes, dpi=160):
    page_render_dir = out_root / "_pages"
    crop_dir = out_root / "crops"
    crop_dir.mkdir(parents=True, exist_ok=True)
    for q in questions:
        crop_paths = []
        for page_no in range(q["page_start"], q["page_end"] + 1):
            boxes = image_boxes.get(page_no, [])
            if not boxes:
                continue
            if page_no == q["page_start"]:
                top = q["crop_start_top"]
            else:
                top = 0
            if page_no == q["page_end"]:
                bottom = max(top + 20, q["answer_top"] - 6)
            else:
                bottom = page_heights[page_no]
            # Is there an actual image inside the question crop before the answer?
            overlap = False
            for b in boxes:
                if b["bottom"] >= top and b["top"] <= bottom:
                    overlap = True
                    break
            # Also include graph pages when question category is data analysis and image exists in crop.
            if not overlap:
                continue
            page_png = render_page(pdf_path, page_no, page_render_dir, dpi=dpi)
            im = Image.open(page_png)
            scale = im.height / page_heights[page_no]
            # Crop full width with margins; keep only pre-answer question area.
            y0 = max(0, int(top * scale))
            y1 = min(im.height, int(bottom * scale))
            if y1 - y0 < 30:
                continue
            # modest horizontal margins matching document content
            x0 = int(45 * scale)
            x1 = min(im.width, int(555 * scale))
            cropped = im.crop((x0, y0, x1, y1))
            rel = Path("assets") / "crops" / f"q{q['seq']:04d}" / f"page{page_no:03d}.png"
            out_file = out_root / rel
            out_file.parent.mkdir(parents=True, exist_ok=True)
            cropped.save(out_file)
            crop_paths.append(str(rel).replace("\\", "/"))
        q["images"] = crop_paths
    # Remove rendered full pages to keep project light; crops are enough.
    # Keep page cache during script run only.
    for f in page_render_dir.glob("*.png"):
        try:
            f.unlink()
        except OSError:
            pass
    try:
        page_render_dir.rmdir()
    except OSError:
        pass


def create_db(db_path: Path, questions, pdf_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript("""
    PRAGMA journal_mode=DELETE;
    CREATE TABLE metadata (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
    CREATE TABLE questions (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      seq INTEGER NOT NULL,
      category TEXT NOT NULL,
      source_number INTEGER,
      stem TEXT NOT NULL,
      options_json TEXT NOT NULL,
      answer TEXT NOT NULL,
      analysis TEXT,
      page_start INTEGER,
      page_end INTEGER,
      images_json TEXT NOT NULL DEFAULT '[]'
    );
    CREATE INDEX idx_questions_category ON questions(category);
    CREATE INDEX idx_questions_seq ON questions(seq);
    """)
    # Do not store the caller's absolute source PDF path in the generated DB;
    # public repositories should not leak local usernames, chat-app paths, etc.
    cur.execute("INSERT INTO metadata(key,value) VALUES(?,?)", ("source_pdf", "Original local PDF path intentionally omitted"))
    cur.execute("INSERT INTO metadata(key,value) VALUES(?,?)", ("source_pdf_name", pdf_path.name))
    cur.execute("INSERT INTO metadata(key,value) VALUES(?,?)", ("question_count", str(len(questions))))
    for q in questions:
        cur.execute(
            """INSERT INTO questions(seq,category,source_number,stem,options_json,answer,analysis,page_start,page_end,images_json)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                q["seq"], q["category"], q["source_number"], q["stem"],
                json.dumps(q["options"], ensure_ascii=False), q["answer"], q["analysis"],
                q["page_start"], q["page_end"], json.dumps(q.get("images", []), ensure_ascii=False)
            )
        )
    conn.commit()
    conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", type=Path)
    ap.add_argument("project", type=Path)
    ap.add_argument("--no-crops", action="store_true")
    args = ap.parse_args()
    lines, page_heights, image_boxes = extract_lines(args.pdf)
    questions = parse_questions(lines)
    if not args.no_crops:
        crop_images(args.pdf, args.project / "static", questions, page_heights, image_boxes)
    create_db(args.project / "data" / "questions.db", questions, args.pdf)
    (args.project / "data" / "questions.json").write_text(json.dumps(questions, ensure_ascii=False, indent=2), encoding="utf-8")
    # diagnostics
    cats = {}
    with_images = 0
    for q in questions:
        cats[q["category"]] = cats.get(q["category"], 0) + 1
        if q.get("images"):
            with_images += 1
    print(f"Extracted {len(questions)} questions")
    print(cats)
    print(f"Questions with image crops: {with_images}")
    for q in questions[:3] + questions[-3:]:
        print(q["seq"], q["category"], q["source_number"], q["answer"], q["stem"][:80].replace("\n", " "), "images", len(q.get("images", [])))

if __name__ == "__main__":
    main()
