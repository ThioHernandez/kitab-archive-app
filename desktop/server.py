#!/usr/bin/env python3
"""Local SQLite server for the Kitab Archive desktop edition."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import unicodedata
import uuid
import webbrowser
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    # Keep user data outside Program Files so updates and uninstalls do not overwrite it.
    USER_DATA_ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    DATA_DIR = USER_DATA_ROOT / "KitabArchive" / "data"
else:
    DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "library.sqlite3"
INDEX_PATH = ROOT / "index.html"
ICON_PATH = ROOT / "assets" / "library.ico"
MAX_BODY = 12 * 1024 * 1024


def connect_db() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize_db() -> None:
    with closing(connect_db()) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS books (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'متاح',
                data_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
            CREATE INDEX IF NOT EXISTS idx_books_author ON books(author);
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)


def json_response(handler: BaseHTTPRequestHandler, data: object, status: int = 200) -> None:
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(payload)


def import_key(value: object) -> str:
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = value.translate(str.maketrans("أإآٱىـ", "ااااي "))
    value = "".join(
        str(unicodedata.decimal(c)) if c.isdecimal() else c
        for c in value if not unicodedata.category(c).startswith("M")
    )
    return " ".join(value.split())


def import_isbn(value: object) -> str:
    key = "".join(c for c in import_key(value) if c in "0123456789x")
    return key if len(key) in (10, 13) else ""


def append_new_books(db: sqlite3.Connection, incoming: list) -> dict:
    # Lock before reading: concurrent imports must check the same committed catalog.
    db.execute("BEGIN IMMEDIATE")
    titles: dict[str, list] = {}
    isbns: dict[str, list] = {}
    ids: set[str] = set()
    numbers: set[str] = set()

    def remember(book: dict) -> None:
        ids.add(str(book["id"]))
        number = import_key(book.get("copyNo"))
        if number:
            numbers.add(number)
        titles.setdefault(import_key(book.get("title")), []).append(book)
        isbn = import_isbn(book.get("isbn"))
        if isbn:
            isbns.setdefault(isbn, []).append(book)

    for row in db.execute("SELECT id, data_json FROM books"):
        remember({**json.loads(row["data_json"]), "id": row["id"]})
    added = duplicates = invalid = 0
    now = datetime.now(timezone.utc).isoformat()
    next_number = 1
    fields = ("title", "author", "category", "publisher", "pubYear", "edition", "pages",
              "isbn", "summary", "authorBio", "keywords", "cabinet", "shelf", "copyNo",
              "status", "borrowerName", "loanDate", "borrowerPhone", "coverUrl")

    def distinct_copy(old: dict, number: str) -> bool:
        old_number = import_key(old.get("copyNo"))
        return bool(number and old_number and number != old_number)

    for raw in incoming:
        if not isinstance(raw, dict) or not isinstance(raw.get("title"), str) or not import_key(raw["title"]):
            invalid += 1
            continue
        book = {
            key: str(raw[key]).strip()
            for key in fields if isinstance(raw.get(key), (str, int)) and not isinstance(raw[key], bool)
        }
        raw_id = raw.get("id")
        source_id = raw_id.strip() if isinstance(raw_id, str) else ""
        number = import_key(book.get("copyNo"))
        isbn = import_isbn(book.get("isbn"))
        author = import_key(book.get("author"))
        edition = import_key(book.get("edition"))
        candidates = titles.get(import_key(book["title"]), ())
        if ((source_id and source_id in ids) or (number and number in numbers)
                or (isbn and any(not distinct_copy(old, number) for old in isbns.get(isbn, ())))
                or any(
                    not distinct_copy(old, number)
                    and not (author and import_key(old.get("author")) and author != import_key(old.get("author")))
                    and not (edition and import_key(old.get("edition")) and edition != import_key(old.get("edition")))
                    and not (isbn and import_isbn(old.get("isbn")) and isbn != import_isbn(old.get("isbn")))
                    for old in candidates
                )):
            duplicates += 1
            continue
        if not number:
            while str(next_number) in numbers:
                next_number += 1
            book["copyNo"] = str(next_number)
            next_number += 1
        # Use a locally generated safe identifier, never markup from an imported ID.
        book["id"] = str(uuid.uuid4())
        book["createdAt"] = book["updatedAt"] = now
        if book.get("status") not in ("متاح", "مُعار", "مفقود"):
            book["status"] = "متاح"
        if book["status"] != "مُعار":
            for key in ("borrowerName", "loanDate", "borrowerPhone"):
                book.pop(key, None)
        db.execute("""
            INSERT INTO books(id,title,author,category,status,data_json,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?)
        """, (book["id"], book["title"], book.get("author", ""), book.get("category", ""),
              book["status"], json.dumps(book, ensure_ascii=False, separators=(",", ":")), now, now))
        remember(book)
        if source_id:
            ids.add(source_id)
        added += 1
    if added:
        db.execute("INSERT INTO app_meta(key,value) VALUES('initialized','1') "
                   "ON CONFLICT(key) DO UPDATE SET value='1'")
    return {"added": added, "duplicates": duplicates, "invalid": invalid}


class Handler(BaseHTTPRequestHandler):
    server_version = "KitabArchiveLocal/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        # Keep the local console useful without logging request bodies or book data.
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def _origin_is_local(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        allowed = {
            f"http://127.0.0.1:{self.server.server_address[1]}",
            f"http://localhost:{self.server.server_address[1]}",
        }
        return origin in allowed

    def _read_json(self) -> object:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("طول الطلب غير صالح") from exc
        if length < 0 or length > MAX_BODY:
            raise ValueError("حجم البيانات أكبر من الحد المسموح")
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("ملف البيانات غير صالح") from exc

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/books":
            with closing(connect_db()) as db:
                rows = db.execute("SELECT data_json FROM books ORDER BY title COLLATE NOCASE, id").fetchall()
                meta = db.execute("SELECT value FROM app_meta WHERE key='initialized'").fetchone()
            books = [json.loads(row["data_json"]) for row in rows]
            json_response(self, {"books": books, "initialized": bool(meta and meta["value"] == "1")})
            return
        if path in ("/", "/index.html"):
            try:
                body = INDEX_PATH.read_bytes()
            except OSError:
                self.send_error(500, "تعذر فتح واجهة النظام")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/assets/"):
            relative = path.lstrip("/")
            asset = (ROOT / relative).resolve()
            if not asset.is_file():
                asset = (ROOT.parent / relative).resolve()
            if not asset.is_file() or not (ROOT in asset.parents or ROOT.parent in asset.parents):
                self.send_error(404)
                return
            content_type = "font/ttf" if asset.suffix.lower() == ".ttf" else "application/octet-stream"
            body = asset.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/books/import":
            self.send_error(404)
            return
        if not self._origin_is_local() or self.headers.get_content_type() != "application/json":
            json_response(self, {"error": "الطلب غير مسموح"}, 403)
            return
        try:
            incoming = self._read_json()
            if isinstance(incoming, dict):
                incoming = incoming.get("books")
            if not isinstance(incoming, list) or len(incoming) > 100_000:
                raise ValueError("قائمة الكتب غير صالحة")
            with closing(connect_db()) as db, db:
                result = append_new_books(db, incoming)
            json_response(self, result, 200)
        except ValueError as exc:
            json_response(self, {"error": str(exc)}, 400)
        except (sqlite3.Error, OSError) as exc:
            print("Database import failed:", type(exc).__name__)
            json_response(self, {"error": "تعذر حفظ الكتب الجديدة"}, 500)

    def do_PUT(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/books":
            self.send_error(404)
            return
        if not self._origin_is_local():
            json_response(self, {"error": "الطلب غير مسموح"}, 403)
            return
        try:
            request = self._read_json()
            books = request.get("books") if isinstance(request, dict) else None
            if not isinstance(books, list):
                raise ValueError("قائمة الكتب غير صالحة")
            if len(books) > 100_000:
                raise ValueError("عدد السجلات يتجاوز الحد المسموح")
            normalized: list[dict[str, object]] = []
            seen: set[str] = set()
            for book in books:
                if not isinstance(book, dict) or not str(book.get("title", "")).strip():
                    continue
                book_id = str(book.get("id", "")).strip()
                if not book_id or book_id in seen:
                    raise ValueError("يوجد سجل بلا رقم فريد أو رقم مكرر")
                seen.add(book_id)
                normalized.append(book)
            now = datetime.now(timezone.utc).isoformat()
            values = []
            for book in normalized:
                values.append((
                    str(book["id"]), str(book.get("title", "")), str(book.get("author", "")),
                    str(book.get("category", "")), str(book.get("status", "متاح")),
                    json.dumps(book, ensure_ascii=False, separators=(",", ":")),
                    str(book.get("createdAt") or now), str(book.get("updatedAt") or now),
                ))
            with closing(connect_db()) as db:
                with db:
                    db.execute("DELETE FROM books")
                    db.executemany("""
                        INSERT INTO books(id,title,author,category,status,data_json,created_at,updated_at)
                        VALUES(?,?,?,?,?,?,?,?)
                    """, values)
                    db.execute("INSERT INTO app_meta(key,value) VALUES('initialized','1') "
                               "ON CONFLICT(key) DO UPDATE SET value='1'")
            json_response(self, {"ok": True, "count": len(normalized)})
        except ValueError as exc:
            json_response(self, {"error": str(exc)}, 400)
        except (sqlite3.Error, OSError) as exc:
            print("Database write failed:", type(exc).__name__)
            json_response(self, {"error": "تعذر حفظ البيانات في قاعدة SQLite"}, 500)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Allow", "GET, PUT, OPTIONS")
        self.end_headers()


def launch_library_window(server: ThreadingHTTPServer, url: str) -> None:
    """Small native launcher; the catalog itself opens in a clean browser app window."""
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("فهرس المكتبة")
    root.geometry("430x265")
    root.resizable(False, False)
    try:
        root.iconbitmap(str(ICON_PATH))
    except (tk.TclError, OSError):
        pass

    frame = ttk.Frame(root, padding=22)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="فهرس المكتبة", font=("Segoe UI", 17, "bold")).pack(anchor="e")
    ttk.Label(frame, text="قاعدة SQLite محفوظة على هذا الجهاز فقط", wraplength=340).pack(anchor="e", pady=(7, 14))
    ttk.Label(frame, text="الحالة: يعمل", foreground="#16724b").pack(anchor="e")
    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(18, 0))
    def close_app() -> None:
        # The serving thread is separate; shutdown must run outside the Tk event loop.
        threading.Thread(target=server.shutdown, daemon=True).start()
        root.destroy()

    ttk.Button(buttons, text="فتح الفهرس", command=lambda: open_catalog(url)).pack(side="right")
    ttk.Button(buttons, text="مجلد النسخ والبيانات", command=open_data_folder).pack(side="right", padx=8)
    ttk.Button(buttons, text="إيقاف النظام", command=close_app).pack(side="left")
    ttk.Label(frame, text="إغلاق النافذة يصغّرها فقط؛ استخدم «إيقاف النظام» لإنهاء التشغيل.", foreground="#6b7280", wraplength=380).pack(anchor="e", pady=(13, 0))

    root.protocol("WM_DELETE_WINDOW", root.iconify)
    root.after(700, lambda: open_catalog(url))
    root.after(1800, root.iconify)
    root.mainloop()


def open_catalog(url: str) -> None:
    if os.name == "nt":
        candidates = [
            shutil.which("msedge"),
            shutil.which("chrome"),
            str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
            str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Microsoft/Edge/Application/msedge.exe"),
            str(Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"),
        ]
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                try:
                    subprocess.Popen([candidate, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return
                except OSError:
                    continue
    webbrowser.open(url)


def open_data_folder() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(str(DATA_DIR))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(DATA_DIR)])
        else:
            subprocess.Popen(["xdg-open", str(DATA_DIR)])
    except OSError:
        pass


def main() -> None:
    initialize_db()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    print("فهرس المكتبة يعمل على هذا الجهاز فقط.")
    print(f"العنوان: {url}")
    print(f"قاعدة البيانات: {DB_PATH}")
    try:
        launch_library_window(server, url)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
