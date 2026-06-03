import json
import os
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import db

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class LibraryHandler(BaseHTTPRequestHandler):
    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, path):
        if path == "/" or path == "":
            path = "/index.html"
        filepath = os.path.join(STATIC_DIR, path.lstrip("/"))
        if not os.path.isfile(filepath):
            self.send_error(404)
            return
        ext = os.path.splitext(filepath)[1].lower()
        mime_map = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".ico": "image/x-icon",
        }
        mime = mime_map.get(ext, "application/octet-stream")
        with open(filepath, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path.startswith("/api/"):
            self._handle_api_get(path, query)
        else:
            self._serve_static(path)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            body = self._read_body()
            self._handle_api_post(path, body)
        else:
            self.send_error(404)

    def do_PUT(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            body = self._read_body()
            self._handle_api_put(path, body)
        else:
            self.send_error(404)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            self._handle_api_delete(path)
        else:
            self.send_error(404)

    def _handle_api_get(self, path, query):
        if path == "/api/books":
            self._send_json(db.list_books())
        elif path == "/api/overdue":
            self._send_json(db.list_overdue())
        elif path == "/api/records":
            self._send_json(db.list_all_records())
        elif path == "/api/top5":
            self._send_json(db.top5_this_month())
        elif path.startswith("/api/books/"):
            parts = path.rstrip("/").split("/")
            if len(parts) == 4 and parts[3] == "history":
                try:
                    book_id = int(parts[2])
                except ValueError:
                    self._send_json({"error": "无效的图书ID"}, 400)
                    return
                self._send_json(db.book_borrow_history(book_id))
            else:
                self._send_json({"error": "未知接口"}, 404)
        else:
            self._send_json({"error": "未知接口"}, 404)

    def _handle_api_post(self, path, body):
        if path == "/api/books":
            result = db.add_book(
                body.get("title", ""),
                body.get("author", ""),
                body.get("isbn", ""),
                body.get("category", "其他"),
                int(body.get("total_copies", 1)),
            )
            if "error" in result:
                self._send_json(result, 400)
            else:
                self._send_json(result, 201)
        elif path == "/api/borrow":
            result = db.borrow_book(
                int(body.get("book_id")),
                body.get("reader_name", ""),
                body.get("reader_phone", ""),
                body.get("borrow_date", ""),
                body.get("expected_return_date", ""),
            )
            if "error" in result:
                self._send_json(result, 400)
            else:
                self._send_json(result, 201)
        elif path == "/api/return":
            result = db.return_book(int(body.get("record_id")))
            if "error" in result:
                self._send_json(result, 400)
            else:
                self._send_json(result)
        else:
            self._send_json({"error": "未知接口"}, 404)

    def _handle_api_put(self, path, body):
        if path.startswith("/api/books/"):
            parts = path.rstrip("/").split("/")
            try:
                book_id = int(parts[3])
            except (ValueError, IndexError):
                self._send_json({"error": "无效的图书ID"}, 400)
                return
            result = db.update_book(
                book_id,
                body.get("title", ""),
                body.get("author", ""),
                body.get("isbn", ""),
                body.get("category", "其他"),
                int(body.get("total_copies", 1)),
            )
            if result is None:
                self._send_json({"error": "图书不存在"}, 404)
            elif "error" in result:
                self._send_json(result, 400)
            else:
                self._send_json(result)
        else:
            self._send_json({"error": "未知接口"}, 404)

    def _handle_api_delete(self, path):
        if path.startswith("/api/books/"):
            parts = path.rstrip("/").split("/")
            try:
                book_id = int(parts[3])
            except (ValueError, IndexError):
                self._send_json({"error": "无效的图书ID"}, 400)
                return
            ok = db.delete_book(book_id)
            if ok:
                self._send_json({"message": "删除成功"})
            else:
                self._send_json({"error": "删除失败，该图书有未归还的借阅记录"}, 400)
        else:
            self._send_json({"error": "未知接口"}, 404)

    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {args[0]}")


def main():
    db.init_db()
    host = "localhost"
    port = 6284
    server = HTTPServer((host, port), LibraryHandler)
    print(f"社区图书馆借阅管理系统已启动: http://{host}:{port}")
    print("按 Ctrl+C 停止服务器")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务器已停止")
        server.server_close()


if __name__ == "__main__":
    main()
