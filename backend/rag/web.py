from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
import re
import socket
import sqlite3
import sys
import webbrowser

from .evidence_index import DATABASE, ROOT, original_for, preview_original
from .ocean_rag import ask, search


ADDRESS = "127.0.0.1"
PORT = 8765
ORIGIN = f"http://{ADDRESS}:{PORT}"


class RagHandler(BaseHTTPRequestHandler):
    def send(self, status, content_type, body, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, value):
        self.send(status, "application/json; charset=utf-8", json.dumps(value, ensure_ascii=False).encode())

    def local_request(self):
        return self.headers.get("Host") == f"{ADDRESS}:{PORT}" and self.headers.get("Origin", ORIGIN) == ORIGIN

    def do_GET(self):
        if not self.local_request():
            return self.send_json(403, {"error": "请通过本地地址打开调试台。"})
        route = re.fullmatch(r"/api/(original|preview)/([a-f0-9]{32})(?:/(\d{1,3}))?", self.path)
        if route:
            try:
                return self.serve_original(*route.groups())
            except FileNotFoundError:
                return self.send_json(404, {"error": "未找到证据或原件。"})
            except (ValueError, OSError, sqlite3.Error):
                return self.send_json(502, {"error": "无法验证或读取本地原件。"})
        assets = {
            "/": ("index.html", "text/html"),
            "/api/examples": ("questions.json", "application/json"),
        }
        if self.path not in assets:
            return self.send_json(404, {"error": "页面不存在。"})
        filename, content_type = assets[self.path]
        self.send(200, f"{content_type}; charset=utf-8", (ROOT / filename).read_bytes())

    def serve_original(self, action, identifier, page_number):
        evidence, payload = original_for(DATABASE, identifier)
        if action == "original":
            mime = "application/xml" if evidence["kind"] == "cf_entry" else "application/pdf"
            return self.send(200, mime, payload, evidence["filename"])
        preview = preview_original(evidence, payload, int(page_number) if page_number else None)
        if isinstance(preview, dict):
            return self.send_json(200, preview)
        return self.send(200, "image/png", preview)

    def do_POST(self):
        if not self.local_request():
            return self.send_json(403, {"error": "请通过本地地址使用调试台。"})
        actions = {"/api/search": search, "/api/ask": ask}
        if self.path not in actions:
            return self.send_json(404, {"error": "接口不存在。"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < length <= 16_384:
                raise ValueError("请输入有效的 JSON 请求。")
            payload = json.loads(self.rfile.read(length))
            question = payload.get("question") if isinstance(payload, dict) else None
            product = payload.get("product") if isinstance(payload, dict) else None
            if not isinstance(question, str) or not question.strip() or len(question) > 2000:
                raise ValueError("问题长度须为 1 至 2000 字符。")
            if product is not None and (not isinstance(product, str) or len(product) > 120):
                raise ValueError("产品标识须为 120 字符以内的文本。")
        except ValueError as error:
            return self.send_json(400, {"error": str(error)})

        try:
            result = actions[self.path](DATABASE, question.strip(), (product or "").strip() or None)
        except (sqlite3.Error, ValueError, OSError, KeyError, IndexError, TypeError) as error:
            return self.send_json(502, {"error": str(error) or "检索或模型调用失败。"})
        self.send_json(200, result)


class RagServer(ThreadingHTTPServer):
    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(60)
        return connection, address

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, socket.timeout)):
            return
        super().handle_error(request, client_address)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="启动本地海洋知识 RAG 调试台")
    parser.add_argument("--open", action="store_true", help="打开浏览器")
    args = parser.parse_args()
    with RagServer((ADDRESS, PORT), RagHandler) as server:
        print(f"RAG 调试台 {ORIGIN}", flush=True)
        if args.open:
            webbrowser.open(ORIGIN)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
