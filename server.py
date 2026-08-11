#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local quiz web server for the extracted Beisen question bank.

Run:
    python3 server.py
Then open http://127.0.0.1:8000
"""
import json
import mimetypes
import sqlite3
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = BASE_DIR / "data" / "questions.db"


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def row_to_question(row, include_answer=False):
    data = {
        "id": row["id"],
        "seq": row["seq"],
        "category": row["category"],
        "source_number": row["source_number"],
        "stem": row["stem"],
        "options": json.loads(row["options_json"] or "[]"),
        "page_start": row["page_start"],
        "page_end": row["page_end"],
        "images": json.loads(row["images_json"] or "[]"),
    }
    if include_answer:
        data["answer"] = row["answer"]
        data["analysis"] = row["analysis"] or ""
    return data


class Handler(SimpleHTTPRequestHandler):
    server_version = "BeisenQuiz/1.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def send_json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, message, status=HTTPStatus.BAD_REQUEST):
        self.send_json({"error": message}, status)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path == "/api/health":
                return self.send_json({"ok": True, "db": str(DB_PATH)})
            if path == "/api/categories":
                with db() as conn:
                    rows = conn.execute(
                        "SELECT category, COUNT(*) AS count FROM questions GROUP BY category ORDER BY MIN(seq)"
                    ).fetchall()
                total = sum(r["count"] for r in rows)
                return self.send_json({
                    "total": total,
                    "categories": [{"name": r["category"], "count": r["count"]} for r in rows],
                })
            if path == "/api/questions":
                category = (qs.get("category", ["全部"])[0] or "全部").strip()
                with db() as conn:
                    if category and category != "全部":
                        rows = conn.execute(
                            "SELECT id, seq, category, source_number, page_start, page_end FROM questions WHERE category=? ORDER BY seq",
                            (category,),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            "SELECT id, seq, category, source_number, page_start, page_end FROM questions ORDER BY seq"
                        ).fetchall()
                return self.send_json({
                    "questions": [dict(r) for r in rows]
                })
            if path == "/api/question":
                raw_id = qs.get("id", [None])[0]
                if not raw_id or not raw_id.isdigit():
                    return self.send_error_json("missing numeric id")
                with db() as conn:
                    row = conn.execute("SELECT * FROM questions WHERE id=?", (int(raw_id),)).fetchone()
                if not row:
                    return self.send_error_json("question not found", HTTPStatus.NOT_FOUND)
                return self.send_json({"question": row_to_question(row, include_answer=False)})
        except Exception as exc:  # keep local debugging friendly
            return self.send_error_json(f"server error: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)
        # SPA fallback: / -> index.html, otherwise static file handling.
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/answer":
            return self.send_error_json("not found", HTTPStatus.NOT_FOUND)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            qid = int(payload.get("id"))
            choice = str(payload.get("choice", "")).strip().upper()
            if not choice:
                return self.send_error_json("missing choice")
            with db() as conn:
                row = conn.execute("SELECT answer, analysis FROM questions WHERE id=?", (qid,)).fetchone()
            if not row:
                return self.send_error_json("question not found", HTTPStatus.NOT_FOUND)
            answer = row["answer"].upper()
            return self.send_json({
                "correct": choice == answer,
                "choice": choice,
                "answer": answer,
                "analysis": row["analysis"] or "暂无解析。",
            })
        except Exception as exc:
            return self.send_error_json(f"server error: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)


def main():
    if not DB_PATH.exists():
        raise SystemExit(f"Database not found: {DB_PATH}")
    mimetypes.add_type("application/javascript", ".js")
    host = "127.0.0.1"
    port = 8000
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"Beisen Quiz running at http://{host}:{port}")
    print(f"Database: {DB_PATH}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
